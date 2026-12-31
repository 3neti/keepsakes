"""Application configuration. Process variables override the repository .env."""
import os
import re
from pathlib import Path

from dotenv import dotenv_values

BASE = Path(__file__).resolve().parent


def environment(path=BASE / ".env"):
    return {**dotenv_values(path, interpolate=False), **os.environ}


class Settings:
    def __init__(self, env):
        mode = env.get("KEEPSAKES_MODE", "local")
        if mode not in {"local", "cloud", "herd"}:
            raise ValueError("Invalid KEEPSAKES_MODE")
        self.builtin = mode == "herd" and env.get("AUTH_PROVIDER") == "builtin"
        self.herd = mode == "herd"
        self.cloud = mode in {"cloud", "herd"}
        if env.get("APP_ENV") == "production" and mode != "cloud":
            raise ValueError("Production requires cloud mode")
        self.port = int(env.get("APP_PORT", 8080 if self.cloud else 8780))
        if not 1024 <= self.port <= 65535:
            raise ValueError("Invalid APP_PORT")
        self.name = env.get("APP_NAME", "My Keepsakes")
        default = "/data" if self.cloud else Path.home() / "InstanceKeepsakes"
        directory = Path(env.get("KEEPSAKES_DATA_DIR", default)).expanduser().resolve()
        self.catalog = Path(env.get("KEEPSAKES_CATALOG", directory / "library.toml")).expanduser().resolve()
        self.data = directory if "KEEPSAKES_DATA_DIR" in env or self.cloud else self.catalog.parent
        if self.data.is_relative_to(BASE):
            raise ValueError("Private data must be outside the application")
        self.bind = env.get("APP_BIND", "0.0.0.0") if mode == "cloud" else "127.0.0.1"
        if self.bind not in {"127.0.0.1", "0.0.0.0"}:
            raise ValueError("Invalid APP_BIND")
        self.origin = f"http://127.0.0.1:{self.port}"
        if not self.cloud:
            return
        self.origin = env.get("APP_URL", "").rstrip("/")
        if not re.fullmatch(r"https://[a-z0-9][a-z0-9.-]*(:[0-9]{1,5})?", self.origin):
            raise ValueError("Set APP_URL to the public HTTPS origin")
        if env.get("AUTH_ENABLED", "true") != "true":
            raise ValueError("Cloud authentication cannot be disabled")
        if self.builtin:
            protected = os.path.lexists(self.data / "identity/library-lock/viewer.required")
            if env.get("APP_BIND", self.bind) != "127.0.0.1" or (not protected and not self.catalog.is_file()):
                raise ValueError("Built-in login requires a local Herd catalog")
            from builtin_auth import Login
            mfa = env.get("AUTH_MFA_ENABLED", "true")
            if mfa not in {"true", "false"} or (mfa == "false" and self.origin != "https://keepsakes.test"):
                raise ValueError("Password-only login requires local Keepsakes Herd")
            days = int(env.get("AUTH_SESSION_DAYS", "0"))
            if not 0 <= days <= 30:
                raise ValueError("Invalid session duration")
            self.login = Login(self.data / "identity" / "builtin", mfa=mfa == "true",
                               lifetime=days * 86400 or 43200)
            return
        if env.get("AUTH_PROVIDER", "oidc") != "oidc":
            raise ValueError("Unsupported authentication provider")
        self.emails = {v.strip().casefold() for v in env.get("AUTH_ALLOWED_EMAILS", "").split(",") if v.strip()}
        self.issuer = env.get("OIDC_ISSUER", "")
        self.audience = env.get("OIDC_AUDIENCE", "")
        if not self.emails or not self.issuer.startswith("https://") or not self.audience:
            raise ValueError("Missing OIDC issuer, audience or email allowlist")
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
        self.key = load_pem_public_key(Path(env["OIDC_PUBLIC_KEY_FILE"]).read_bytes())
        if not isinstance(self.key, RSAPublicKey) or self.key.key_size < 2048:
            raise ValueError("Expected RSA verification key")
        if not self.catalog.is_file() or not self.data.is_dir():
            raise ValueError("Mount the private catalog and data directory")
        self.storage = env.get("STORAGE_DRIVER", "local")
        if self.storage not in {"local", "spaces"}:
            raise ValueError("Invalid STORAGE_DRIVER")
        self.limit = int(env.get("MEDIA_CACHE_SIZE_MB", "0")) * 1024**2
        if self.limit < 0:
            raise ValueError("Invalid cache size")
        self.secrets = Path(env.get("MEDIA_KEYS_DIR", "/run/secrets"))
        self.remote = None
        if self.storage == "spaces":
            from saved_sync import spaces
            self.bucket = env["SPACES_BUCKET"]
            self.remote = spaces(Path(env["SPACES_CREDENTIALS_FILE"]), env["SPACES_REGION"])

    def authorized(self, header):
        import jwt
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return False
        try:
            claims = jwt.decode(token, self.key, algorithms=["RS256"], issuer=self.issuer,
                                audience=self.audience, options={"require": [
                                    "exp", "iat", "sub", "email", "email_verified"]})
            return (claims["email_verified"] is True and isinstance(claims["email"], str)
                    and claims["email"].casefold() in self.emails)
        except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
            return False
