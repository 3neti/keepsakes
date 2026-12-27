"""Single-owner login for the local HTTPS Herd viewer."""
from contextlib import closing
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

COOKIE = "__Host-keepsakes-local"
LIFETIME = 12 * 3600
FORM = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in · My Keepsakes</title>
<style>
*{box-sizing:border-box}body{background:#f5f3ee;color:#163c38;font:1rem/1.5 system-ui}
main{max-width:26rem;margin:8vh auto;padding:1.6rem;background:#fffef9;border-radius:1rem}
h1{font-family:Georgia,serif;margin:0}input,button{display:block;width:100%;font:inherit;
padding:.65rem;border:1px solid #78968c;border-radius:.5rem;margin:.3rem 0 1rem}
button{color:white;background:#15564d;cursor:pointer}strong{color:#983119}
</style><main><h1>My Keepsakes</h1><p>Sign in to your private library.</p>ERROR
<form action="/auth/login" method="post">
<label>Email<input name="email" type="email" autocomplete="username" required></label>
<label>Password<input name="password" type="password" autocomplete="current-password" required></label>
<label>Authenticator or recovery code<input name="code" autocomplete="one-time-code" autocapitalize="none" spellcheck="false" required></label>
<button>Sign in</button></form></main></html>"""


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
    def __init__(self, folder, *, mfa=True, lifetime=LIFETIME):
        self.mfa = mfa
        self.lifetime = lifetime
        self.form = FORM
        if not mfa:
            self.form = FORM.replace('Email<input name="email" type="email"',
                                     'Email or username<input name="email" type="text" autocapitalize="none"')
            self.form = "\n".join(line for line in self.form.splitlines() if 'name="code"' not in line)
        self.file = folder / "auth.sqlite"
        self.cipher = Fernet((folder / "seed.key").read_bytes())
        with self.connect() as db:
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

    def revoke(self, token=None):
        with self.connect() as db, db:
            if token is None:
                db.execute("DELETE FROM sessions")
            else:
                db.execute("DELETE FROM sessions WHERE hash=?", (self.session_hash(token),))

    def authenticate(self, email, password, code):
        with self.connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            db.execute("DELETE FROM attempts WHERE at<=?", (now-300,))
            if db.execute("SELECT count(*) FROM attempts").fetchone()[0] >= 5:
                return 429
            db.execute("INSERT INTO attempts VALUES (?)", (now,))
            owner, salt, expected, encrypted, last = db.execute("SELECT * FROM owner").fetchone()
            identifiers = {owner} if self.mfa else {owner, "owner"}
            if not hmac.compare_digest(derive(password, salt), expected) or email.strip().casefold() not in identifiers:
                return 401
            if self.mfa:
                step = counter(self.cipher.decrypt(encrypted).decode(), code)
                if step > last:
                    db.execute("UPDATE owner SET last=?", (step,))
                elif not db.execute("DELETE FROM recovery WHERE hash=?", (digest(code.strip()),)).rowcount:
                    return 401
            db.execute("DELETE FROM attempts")
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            token = secrets.token_urlsafe(32)
            db.execute("INSERT INTO sessions VALUES (?,?)", (self.session_hash(token), now+self.lifetime))
            return token

    async def handle(self, request, call_next, origin):
        path = request.url.path
        token = request.cookies.get(COOKIE, "")
        if request.method == "POST" and request.headers.get("origin") != origin:
            return Response(status_code=403)
        if path == "/auth/login":
            return await self.login(request)
        if path == "/auth/logout" and request.method == "POST":
            await run_in_threadpool(self.revoke, token)
            result = Response(status_code=204)
            result.delete_cookie(COOKIE, secure=True, httponly=True)
            return result
        if not await run_in_threadpool(self.active, token):
            if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse("/auth/login", 303)
            return Response(status_code=401)
        return await call_next(request)

    async def login(self, request):
        policy = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                  "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"}
        if request.method == "GET":
            return HTMLResponse(self.form.replace("ERROR", ""), headers=policy)
        if request.method != "POST" or request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
            return Response(status_code=405)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 8192:
                return Response(status_code=413)
        try:
            fields = parse_qs(body.decode(), max_num_fields=3, errors="strict")
            args = (fields["email"][0], fields["password"][0], fields["code"][0] if self.mfa else "")
        except (KeyError, ValueError):
            return Response(status_code=400)
        result = await run_in_threadpool(self.authenticate, *args)
        if isinstance(result, int):
            message = ("Too many attempts. Try again in five minutes." if result == 429 else
                       "Check your sign-in details and use a fresh code." if self.mfa else
                       "Check your email or username and password.")
            return HTMLResponse(self.form.replace("ERROR", f'<strong role="alert">{message}</strong>'),
                                status_code=result, headers=policy)
        response = RedirectResponse("/", 303)
        response.set_cookie(COOKIE, result, secure=True, httponly=True, samesite="lax", max_age=self.lifetime)
        return response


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
