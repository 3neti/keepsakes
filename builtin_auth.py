"""Single-owner login for the local HTTPS Herd viewer."""
from contextlib import closing
from contextvars import ContextVar
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import parse_qs

from cryptography.fernet import Fernet
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response
import pyotp
from jinja2 import Environment, FileSystemLoader

COOKIE = "__Host-keepsakes-local"
LIFETIME = 12 * 3600
PENDING = "__Host-keepsakes-pending"
FORM = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                   autoescape=True).get_template("login.html")


def digest(value):
    return hashlib.sha256(value.encode()).digest()


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=256*1024**2)


def clean_code(code):
    code = code.strip()
    if re.fullmatch(r"[0-9]{3}\s+[0-9]{3}", code):
        return code[:3] + code[-3:]
    return code


def counter(seed, code):
    code = clean_code(code)
    if re.fullmatch(r"[0-9]{6}", code):
        try:
            return pyotp.TOTP(seed).verify_and_get_timecode(code, valid_window=1)
        except pyotp.exceptions.OTPVerificationError:
            pass
    return -1


def enroll(folder, email, password, seed, last, codes):
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(password) < 15 or last < 0:
        raise ValueError("Check email, password length and authenticator.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    salt = secrets.token_bytes(16)
    key = Fernet.generate_key()
    (folder / "seed.key").write_bytes(key)
    with closing(sqlite3.connect(folder / "auth.sqlite")) as db, db:
        db.executescript("""
            CREATE TABLE owner(email TEXT, salt BLOB, password BLOB, seed BLOB, last INTEGER);
            CREATE TABLE recovery(hash BLOB PRIMARY KEY);
            CREATE TABLE sessions(hash BLOB PRIMARY KEY, expires INTEGER);
            CREATE TABLE attempts(at INTEGER);
        """)
        db.execute("INSERT INTO owner VALUES (?,?,?,?,?)", (email.casefold(), salt, derive(password, salt),
                   Fernet(key).encrypt(seed.encode()), last))
        db.executemany("INSERT INTO recovery VALUES (?)", [(digest(code),) for code in codes])


class Login:
    viewer_scope = ContextVar("viewer_scope", default=None)
    tray_scope = ContextVar("tray_scope", default="")

    def __init__(self, folder, *, mfa=True, lifetime=LIFETIME):
        self.vault = None
        vault = folder.parent / "library-lock"
        if os.path.lexists(vault):
            from library_lock import LibraryLock
            if not mfa or vault.is_symlink():
                raise ValueError("Library lock requires MFA and a private directory")
            self.vault = LibraryLock(vault / "media.vault")
        self.mfa = mfa
        self.lifetime = lifetime
        self.file = folder / "auth.sqlite"
        self.cipher = Fernet((folder / "seed.key").read_bytes())
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS challenges(hash BLOB PRIMARY KEY, expires INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS code_failures(at INTEGER)")
            self.cipher.decrypt(db.execute("SELECT seed FROM owner").fetchone()[0])

    def connect(self):
        return closing(sqlite3.connect(self.file.as_uri() + "?mode=rw", uri=True))

    def session_hash(self, token):
        # A password-only session cannot satisfy a later MFA policy.
        return digest(token if self.mfa else "password:" + token)

    def active(self, token):
        if not token:
            return False
        with self.connect() as db:
            return db.execute("SELECT 1 FROM sessions WHERE hash=? AND expires>?",
                              (self.session_hash(token), time.time())).fetchone() is not None

    def revoke(self, token=None, pending=""):
        with self.connect() as db, db:
            if token is None:
                db.execute("DELETE FROM sessions")
                db.execute("DELETE FROM challenges")
            else:
                db.execute("DELETE FROM sessions WHERE hash=?", (self.session_hash(token),))
                db.execute("DELETE FROM challenges WHERE hash=?", (digest(pending),))

    def issue(self, db):
        now = int(time.time())
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?,?)", (self.session_hash(token), now+self.lifetime))
        response = RedirectResponse("/", 303)
        response.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="lax", max_age=self.lifetime)
        response.delete_cookie(PENDING, secure=True, httponly=True)
        return response

    def page(self, message="", status=200, expires=None):
        nonce = secrets.token_urlsafe()
        policy = ("default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                  f"script-src 'nonce-{nonce}'; base-uri 'none'; frame-ancestors 'none'")
        html = FORM.render(message=message, expires=expires, nonce=nonce)
        result = HTMLResponse(html, status_code=status, headers={"Content-Security-Policy": policy})
        if not expires:
            result.delete_cookie(PENDING, secure=True, httponly=True)
        return result

    def process(self, pending, action, fields):
        with self.connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            db.execute("DELETE FROM challenges WHERE expires<=?", (now,))
            row = db.execute("SELECT expires FROM challenges WHERE hash=?", (digest(pending),)).fetchone()
            if action in {"show", "expired", "retry"}:
                if row and self.mfa:
                    message = "Incorrect, expired or already used code. Try again." if action == "retry" else ""
                    return self.page(message, expires=row[0])
                return self.page("Verification expired. Sign in again." if action != "show" else "")
            if action in {"cancel", "password"}:
                db.execute("DELETE FROM challenges WHERE hash=?", (digest(pending),))
                if action == "cancel":
                    return self.page()
            if action == "verify" and (not self.mfa or not row):
                return self.page("Verification expired. Sign in again.", 401)
            db.execute("DELETE FROM code_failures WHERE at<=?", (now-300,))
            failures = db.execute("SELECT count(*) FROM code_failures").fetchone()[0]
            if self.mfa and failures >= 5:
                return self.page("Too many code attempts. Try again in five minutes.", 429)
            if action == "verify":
                code = fields["code"][0].strip()
                encrypted, last = db.execute("SELECT seed,last FROM owner").fetchone()
                step = counter(self.cipher.decrypt(encrypted).decode(), code)
                if step > last:
                    db.execute("UPDATE owner SET last=?", (step,))
                elif not db.execute("DELETE FROM recovery WHERE hash=?", (digest(code),)).rowcount:
                    db.execute("INSERT INTO code_failures VALUES (?)", (now,))
                    if failures == 4:
                        db.execute("DELETE FROM challenges")
                        return self.page("Too many code attempts. Try again in five minutes.", 429)
                    return RedirectResponse("/auth/login?retry=1", 303)
                db.execute("DELETE FROM challenges")
                db.execute("DELETE FROM code_failures")
                return self.issue(db)
            db.execute("DELETE FROM attempts WHERE at<=?", (now-300,))
            if db.execute("SELECT count(*) FROM attempts").fetchone()[0] >= 5:
                return self.page("Too many sign-in attempts. Try again in five minutes.", 429)
            owner, salt, expected = db.execute("SELECT email,salt,password FROM owner").fetchone()
            valid = hmac.compare_digest(derive(fields["password"][0], salt), expected)
            if not valid or fields["email"][0].strip().casefold() not in {owner, "owner"}:
                db.execute("INSERT INTO attempts VALUES (?)", (now,))
                return self.page("Incorrect email, username or password.", 401)
            db.execute("DELETE FROM attempts")
            if not self.mfa:
                return self.issue(db)
            challenge = secrets.token_urlsafe(32)
            db.execute("INSERT INTO challenges VALUES (?,?)", (digest(challenge), int(time.time())+300))
            result = RedirectResponse("/auth/login", 303)
            result.set_cookie(PENDING, challenge, secure=True, httponly=True, samesite="strict", max_age=300)
            return result

    async def handle(self, request, call_next, origin):
        path = request.url.path
        token = request.cookies.get(COOKIE, "")
        if request.method == "POST" and request.headers.get("origin") != origin:
            return Response(status_code=403)
        if path == "/auth/login":
            return await self.login(request)
        if path == "/auth/logout" and request.method == "POST":
            if self.vault and self.vault.session == self.session_hash(token):
                self.vault.clear()
            await run_in_threadpool(self.revoke, token, request.cookies.get(PENDING, ""))
            result = Response(status_code=204)
            result.delete_cookie(PENDING, secure=True, httponly=True)
            result.delete_cookie(COOKIE, secure=True, httponly=True)
            return result
        if not await run_in_threadpool(self.active, token):
            if request.method == "GET" and request.scope["path"].startswith("/manual/"):
                request.state.public_manual = True
                return await call_next(request)
            if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse("/auth/login", 303)
            return Response(status_code=401)
        if self.vault:
            session = self.session_hash(token)
            if path == "/auth/unlock":
                return await self.vault.unlock(request, session)
            if path == "/auth/lock" and request.method == "POST":
                if self.vault.session == session:
                    self.vault.clear()
                return Response(status_code=204)
            if not self.vault.active(session, touch=path not in {"/auth/check", "/static/session.js"}):
                if request.method == "GET" and request.scope["path"].startswith("/manual/"):
                    request.state.public_manual = True
                    return await call_next(request)
                if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
                    return RedirectResponse("/auth/unlock", 303)
                return Response(status_code=423)
            if path == "/auth/check":
                return Response(status_code=204, headers={"X-Library-Lock": "enabled"})
            request.state.media_keys = self.vault.keys
        # Separate browser selections across logins without exposing the session cookie.
        viewer_token = self.viewer_scope.set(self.vault.viewer if self.vault else None)
        scope = self.tray_scope.set(digest("selection-tray:" + token).hex())
        try:
            return await call_next(request)
        finally:
            self.tray_scope.reset(scope)
            self.viewer_scope.reset(viewer_token)

    async def login(self, request):
        pending = request.cookies.get(PENDING, "")
        if request.method == "GET":
            action = next((key for key in ("expired", "retry") if key in request.query_params), "show")
            return await run_in_threadpool(self.process, pending, action, {})
        if request.method != "POST" or request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
            return Response(status_code=405)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 8192:
                return Response(status_code=413)
        try:
            fields = parse_qs(body.decode(), max_num_fields=3, errors="strict")
            action = fields.get("action", ["password"])[0]
            required = {"password": {"email", "password"}, "verify": {"action", "code"}, "cancel": {"action"}}
            if set(fields) != required[action] or any(len(v) != 1 for v in fields.values()):
                return Response(status_code=400)
        except (KeyError, ValueError):
            return Response(status_code=400)
        return await run_in_threadpool(self.process, pending, action, fields)


def setup():
    from getpass import getpass
    import qrcode
    import sys
    os.umask(0o077)
    folder = Path.home() / "InstanceKeepsakes/identity/builtin"
    if sys.argv[1:] == ["--revoke-all"]:
        Login(folder).revoke()
        print("All built-in sessions revoked.")
        return
    if folder.exists() or not sys.stdin.isatty():
        raise SystemExit("Use an interactive Terminal for first enrollment only.")
    email = input("Your sign-in email: ").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SystemExit("Enter a valid email.")
    password = getpass("New password (at least 15 characters): ")
    if not 15 <= len(password) <= 256 or password != getpass("Repeat password: "):
        raise SystemExit("Passwords must match and contain 15–256 characters.")
    seed = pyotp.random_base32()
    qr = qrcode.QRCode(border=4)
    qr.add_data(pyotp.TOTP(seed).provisioning_uri(email, issuer_name="My Keepsakes Local"))
    print("Scan this private QR in your authenticator. Keep the old entry for now.")
    qr.print_ascii(tty=True, invert=True)
    last = counter(seed, getpass("Enter the six-digit code from My Keepsakes Local: ").strip())
    print("\033[2J\033[3J\033[H", end="")
    if last < 0:
        raise SystemExit("Code did not match. Restart setup with a new QR.")
    codes = [secrets.token_hex(16) for _ in range(10)]
    print("Save these single-use recovery codes separately from this Mac before continuing.")
    print(*codes, sep="\n")
    if input("Type SAVED once recorded: ").strip() != "SAVED":
        raise SystemExit("Enrollment cancelled.")
    print("\033[2J\033[3J\033[H", end="")
    enroll(folder, email, password, seed, last, codes)
    print("Enrollment complete. Return to Codex for activation. Keep all codes private.")


if __name__ == "__main__":
    setup()
