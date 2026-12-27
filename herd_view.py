"""Run the real catalog behind an already enrolled, pinned local Herd issuer."""
import os
from pathlib import Path
import ssl
import sys

import httpx
import uvicorn

from oidc_gateway import create_gateway

ORIGIN = "https://keepsakes.test"
ISSUER = "https://keepsakes-id.test/realms/keepsakes"
PORT = 19445


def main():
    os.umask(0o077)
    root = Path.home() / "InstanceKeepsakes"
    if "--builtin" in sys.argv or (root / "identity" / "use-builtin").exists():
        os.environ.update(KEEPSAKES_MODE="herd", APP_ENV="local", APP_NAME="My Keepsakes",
                          KEEPSAKES_CATALOG=str(root / "library.toml"), KEEPSAKES_DATA_DIR=str(root),
                          APP_PORT=str(PORT), APP_URL=ORIGIN, AUTH_PROVIDER="builtin")
        from app import app, settings
        if not settings.builtin:
            raise SystemExit("Built-in authentication required")
        uvicorn.run(app, host="127.0.0.1", port=PORT, proxy_headers=False, access_log=False)
        return
    key = root / "herd-issuer.pem"
    if not key.is_file():
        raise SystemExit("Missing enrolled issuer public key. No access granted.")
    ca = Path.home() / "Library/Application Support/Herd/config/valet/CA/LaravelValetCASelfSigned.pem"
    tls = ssl.create_default_context(cafile=str(ca))
    os.environ.update(KEEPSAKES_MODE="herd", APP_ENV="local", APP_NAME="My Keepsakes",
                      KEEPSAKES_CATALOG=str(root / "library.toml"), KEEPSAKES_DATA_DIR=str(root),
                      APP_PORT=str(PORT), APP_URL=ORIGIN, OIDC_ISSUER=ISSUER,
                      OIDC_AUDIENCE="rehearsal", OIDC_PUBLIC_KEY_FILE=str(key),
                      AUTH_ALLOWED_EMAILS="owner@example.org", STORAGE_DRIVER="local")
    from app import app, settings, read_catalog
    import jwt

    with httpx.Client(verify=tls, trust_env=False) as client:
        keys = client.get(ISSUER + "/protocol/openid-connect/certs").raise_for_status().json()["keys"]
    if not any(k.get("alg") == "RS256" and k.get("use") == "sig"
               and jwt.PyJWK.from_dict(k).key.public_numbers() == settings.key.public_numbers() for k in keys):
        raise SystemExit("The identity realm has changed. Recheck enrollment before changing the pin.")
    cards = read_catalog(settings.catalog, counts=False)
    if not cards or any(c["port"] in {19443, 19444, 9101} for c in cards):
        raise SystemExit("Check the local library catalog")
    prefix = ISSUER + "/protocol/openid-connect/"
    metadata = dict(authorization_endpoint=prefix+"auth", token_endpoint=prefix+"token",
                    end_session_endpoint=prefix+"logout")
    gateway = create_gateway(app, settings, metadata, tls)
    uvicorn.run(gateway, host="127.0.0.1", port=PORT, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
