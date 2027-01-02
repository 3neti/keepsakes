"""Session-bound, single-writer bridge from the local picker to PhotoBatches."""
import asyncio
import base64
import json
import secrets
from zipfile import BadZipFile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from photo_sync import status as backup_status
from photo_cleanup import QUARANTINE
from photo_batches import MAX_COUNT, MAX_IMAGE, PhotoBatches, Selection


async def limited(request, limit):
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > limit:
            raise ValueError("Request too large")
        body.extend(part)
    return bytes(body)


class Upload:
    def __init__(self, store, count, label):
        self.store = store
        self.count = count
        self.index = 0
        self.token = secrets.token_hex(16)
        self.key = AESGCM.generate_key(bit_length=256)
        self.writer = store.begin(label)
        self.timer = None

    def advance(self, payload, reviewed=False):
        if payload is not None:
            # Herd may spool request bodies. Only ciphertext crosses that boundary.
            aad = str(self.index).encode() + (b"/review-v1" if reviewed else b"")
            data = AESGCM(self.key).decrypt(payload[:12], payload[12:], aad)
            if reviewed:
                header, separator, raw = data.partition(b"\n")
                if not separator or len(header) > 80:
                    raise ValueError("Missing selection")
                sha, category = header.decode("ascii").split("/")
                data = Selection(raw, category, sha)
            result = self.writer.send(data)
            self.index += 1
            return result
        try:
            self.writer.send(None)
        except StopIteration as done:
            return done.value
        raise ValueError("Incomplete batch")


class PhotoUploads:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.decoder = asyncio.Semaphore(2)
        self.job = None

    def close(self):
        if self.job:
            job, self.job = self.job, None
            if job.timer:
                job.timer.cancel()
            job.writer.close()

    async def expire(self, job):
        async with self.lock:
            if job is self.job:
                self.close()

    def arm(self, job):
        if job.timer:
            job.timer.cancel()
        job.timer = asyncio.get_running_loop().call_later(
            120, lambda: asyncio.create_task(self.expire(job)))

    async def picture(self, request, settings, batch, item, kind):
        # Only metadata-free JPEG derivatives may render inline.
        if kind not in {"thumb", "preview"}:
            return Response(status_code=404)
        try:
            store = PhotoBatches.for_request(settings, request)
            data = await run_in_threadpool(store.read, batch, item, kind)
            return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
        except (ValueError, OSError, KeyError, InvalidTag, BadZipFile):
            return Response(status_code=404)

    async def handle(self, request, settings, action):
        if not settings.builtin or not settings.herd:
            return Response(status_code=404)
        if request.headers.get("origin") != settings.origin:
            return Response(status_code=403)
        try:
            store = PhotoBatches.for_request(settings, request)
        except (PermissionError, KeyError):
            return Response(status_code=423)
        if action in {"review-key", "thumb", "preview"}:
            # A fresh Viewer is created on each unlock. Never persist the transport key.
            if not hasattr(store.viewer, "photo_review_key"):
                store.viewer.photo_review_key = AESGCM.generate_key(bit_length=256)
            key = store.viewer.photo_review_key
            if action == "review-key":
                return JSONResponse(dict(key=base64.b64encode(key).decode()),
                                    headers={"Cache-Control": "private, no-store"})
            if request.headers.get("content-type") != "application/octet-stream":
                return Response(status_code=415)
            try:
                async with self.decoder:
                    body = await asyncio.wait_for(limited(request, MAX_IMAGE + 28), 60)
                    data = AESGCM(key).decrypt(body[:12], body[12:], action.encode())
                    result = await run_in_threadpool(store.review, data, action)
                    return JSONResponse(result, headers={"Cache-Control": "private, no-store"})
            except PermissionError:
                return Response(status_code=423)
            except (ValueError, ClientDisconnect, TimeoutError):
                return Response(status_code=422)
            except (OSError, KeyError, InvalidTag, BadZipFile):
                return Response(status_code=503)
        if action == "receipts":
            try:
                def history():
                    batches = store.catalog()
                    identity = store._identity()
                    result = [(b, backup_status(store.root, b["id"], identity=identity)) for b in batches]
                    store._identity()
                    return result
                batches = await run_in_threadpool(history)
                return JSONResponse([dict(batch=b["id"], label=b["label"], added=b["day"],
                                          backup=info.get("state", "pending"), verified=info.get("verified"),
                                          quarantined=(store.root / QUARANTINE / (b["id"] + ".kphoto")).is_file(),
                                          items=[r["id"] for r in b["rows"]],
                                          categories=[r["cat"] for r in b["rows"]])
                                     for b, info in reversed(batches)], headers={"Cache-Control": "private, no-store"})
            except (ValueError, OSError, KeyError, InvalidTag, BadZipFile):
                return Response(status_code=503)
        if action not in {"start", "picture", "finish", "cancel"}:
            return Response(status_code=404)
        async with self.lock:
            job = self.job
            if job and job.store.viewer is not store.viewer:
                self.close()
                job = None
            if action == "start":
                if job:
                    return Response(status_code=409)
            elif (not job or job.store.session != store.session or
                  request.headers.get("x-photo-upload") != job.token):
                return Response(status_code=409)
            try:
                if action == "cancel":
                    self.close()
                    return Response(status_code=204)
                if action == "start":
                    data = json.loads(await asyncio.wait_for(limited(request, 2048), 10))
                    count = data["count"]
                    if type(count) is not int or not 1 <= count <= MAX_COUNT:
                        raise ValueError
                    job = self.job = Upload(store, count, data["label"])
                    await run_in_threadpool(next, job.writer)
                    self.arm(job)
                    return JSONResponse(dict(token=job.token, key=base64.b64encode(job.key).decode()))
                if action == "picture":
                    if (job.index >= job.count or request.headers.get("x-photo-index") != str(job.index)
                            or request.headers.get("content-type") != "application/octet-stream"):
                        raise ValueError
                    reviewed = request.headers.get("x-photo-format") == "review-v1"
                    limit = MAX_IMAGE + 28 + (81 if reviewed else 0)
                    body = await asyncio.wait_for(limited(request, limit), 60)
                    result = await run_in_threadpool(job.advance, body, reviewed)
                    self.arm(job)
                    return JSONResponse(result)
                if job.index != job.count:
                    raise ValueError
                result = await run_in_threadpool(job.advance, None)
                self.close()
                if result['imported']:
                    from photo_projection import refresh
                    result['visible'] = await run_in_threadpool(refresh, store)
                return JSONResponse(result)
            except (ValueError, TypeError, KeyError, InvalidTag, ClientDisconnect, TimeoutError):
                self.close()
                return Response(status_code=422)
            except PermissionError:
                self.close()
                return Response(status_code=423)
            except asyncio.CancelledError:
                self.close()
                raise
            except Exception:
                self.close()
                return Response(status_code=503)
