"""Serve trusted, read-only MkDocs exports without executing catalog programs."""
import hashlib
import json
import mimetypes
import re
import subprocess
from pathlib import Path
import tempfile
import threading

from fastapi.responses import FileResponse, Response


def inside(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Missing or unsafe collection file")
    return path


CACHE_LOCK = threading.Lock()


class Collection:
    def __init__(self, settings, card, media_keys=None, *, catalog=None):
        self.settings = settings
        self.vault_key = None
        root = (catalog or settings.catalog).parent
        search = inside(root, card["search"])
        self.site = search.parent.parent
        if (search.parts[-2:] != ("search", "search_index.json") or self.site == root
                or not self.site.is_relative_to(root) or not (self.site / "index.html").is_file()):
            raise ValueError("Expected a dedicated published site directory")
        if card.get("herd_site"):
            if not settings.herd or self.site.name != "site":
                raise ValueError("Expected a private Herd site")
            self.paths = {}
            return
        self.paths = json.loads(inside(root, card["identity"]).read_text())
        if media_keys is not None:
            self.vault_key = media_keys[card["identity"]].encode()
            folder = inside(root, card["identity"]).parent
            self.items = json.loads(inside(folder, "index.json").read_text())
            self.media_root = settings.data / folder.relative_to(root)
            return
        if not self.paths:
            return
        self.items = json.loads(inside(root, card["manifest"]).read_text())
        if not re.fullmatch(r"[a-zA-Z0-9_-]+[.]agekey", card["key_file"]):
            raise ValueError("Invalid identity filename")
        self.key = inside(settings.secrets.resolve(), card["key_file"])
        for item in self.paths.values():
            if not re.fullmatch("[0-9a-f]{32}", item) or item not in self.items:
                raise ValueError("Invalid media mapping")
        if settings.remote is None:
            self.objects = (root / card["objects"]).resolve()
            if not self.objects.is_relative_to(root) or not self.objects.is_dir():
                raise ValueError("Invalid local object directory")

    def media(self, item):
        cfg = self.settings
        record = self.items[item]
        name = item + ".age"
        if self.vault_key is not None:
            from library_lock import decrypt_media
            return decrypt_media(self.media_root, name, record, self.vault_key)
        cache = cfg.data / "media-cache"
        file = cache / name
        with CACHE_LOCK:
            hit = bool(cfg.remote and cfg.limit and file.is_file())
            if not cfg.remote:
                encrypted = inside(self.objects, name).read_bytes()
            elif hit:
                encrypted = file.read_bytes()
            else:
                with cfg.remote.get_object(Bucket=cfg.bucket, Key=name)["Body"] as stream:
                    encrypted = stream.read(record["encrypted"] + 1)
            try:
                if len(encrypted) != record["encrypted"]:
                    raise ValueError
                data = subprocess.run(["age", "-d", "-i", self.key], input=encrypted,
                                      capture_output=True, timeout=45, check=True).stdout
                if hashlib.sha256(data).hexdigest() != record["sha"]:
                    raise ValueError
            except Exception:
                if hit:
                    file.unlink(missing_ok=True)
                raise
            if cfg.remote and len(encrypted) <= cfg.limit and not hit:
                cache.mkdir(mode=0o700, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
                    temp.write(encrypted)
                Path(temp.name).replace(file)
                size = 0
                for entry in sorted(cache.glob("*.age"), key=lambda p: p.stat().st_mtime_ns, reverse=True):
                    size += entry.stat().st_size
                    if size > cfg.limit:
                        entry.unlink(missing_ok=True)
            return data, record["mime"]

    def response(self, path, request, decorate):
        item = self.paths.get("/" + path)
        if not item:
            try:
                file = inside(self.site, path + "index.html" if not path or path.endswith("/") else path)
            except ValueError:
                return Response(status_code=404)
            if file.suffix != ".html":
                if isinstance(file, Path):
                    return FileResponse(file)
                try:
                    data = file.read_bytes()
                except Exception:
                    return Response(status_code=503, headers={"Cache-Control": "private, no-store"})
                mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            else:
                data = decorate(file.read_bytes())
                mime = "text/html"
        else:
            try:
                data, mime = self.media(item)
            except Exception:
                return Response(status_code=503)
        size = len(data)
        headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"}
        status = 200
        if value := request.headers.get("range"):
            match = re.fullmatch(r"bytes=([0-9]{0,16})-([0-9]{0,16})", value)
            left, right = match.groups() if match else ("", "")
            start = int(left) if left else max(0, size - int(right or 0))
            end = min(size - 1, int(right)) if left and right else size - 1
            if start > end:
                return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            data = data[start:end + 1]
            status = 206
        headers["Content-Length"] = str(len(data))
        return Response(data if request.method == "GET" else b"", status, headers, mime)
