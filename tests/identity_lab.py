"""Disposable HTTPS Keycloak realm for the private library acceptance test."""
import base64
import ipaddress
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pyotp
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

IMAGE = "quay.io/keycloak/keycloak:26.8.4"
HERD = os.environ.get("KEEPSAKES_HERD_LAB") == "1"
PROVIDER = "https://keepsakes-id.test" if HERD else "https://localhost:29443"
ISSUER = PROVIDER + "/realms/keepsakes"
ORIGIN = "https://keepsakes.test" if HERD else "https://127.0.0.1:29444"
CALLBACK = ORIGIN + "/auth/callback"
CLIENT = "rehearsal"


def certificate(directory, host):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, host)])
    name = x509.DNSName(host) if host == "localhost" else x509.IPAddress(ipaddress.ip_address(host))
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=2)).not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([name]), critical=False)
            .sign(key, hashes.SHA256()))
    (directory / "tls.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (directory / "tls.key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def make_realm(accounts, interactive=False):
    users = []
    for username in ("owner", "guest"):
        password = secrets.token_urlsafe(24)
        secret = secrets.token_hex(16)
        accounts[username] = (password, pyotp.TOTP(base64.b32encode(secret.encode()).decode()))
        users.append(dict(username=username, email=username + "@example.org", enabled=True,
                          emailVerified=True, firstName="Test", lastName=username, totp=True,
                          credentials=[
                              dict(type="password", value=password, temporary=False),
                              dict(type="otp", userLabel="Lab", secretData=json.dumps(dict(value=secret)),
                                   credentialData=json.dumps(dict(subType="totp", digits=6, counter=0,
                                                                  period=30, algorithm="HmacSHA1")))
                          ]))
    if interactive:
        owner = users[0]
        owner["totp"] = False
        owner["credentials"] = owner["credentials"][:1]
        owner["requiredActions"] = ["CONFIGURE_TOTP"]
        users = [owner]
    client = dict(clientId=CLIENT, enabled=True, publicClient=True, protocol="openid-connect",
                  standardFlowEnabled=True, directAccessGrantsEnabled=False,
                  redirectUris=[CALLBACK], attributes={"pkce.code.challenge.method": "S256",
                  "post.logout.redirect.uris": ORIGIN + "/signed-out"})
    return dict(realm="keepsakes", enabled=True, sslRequired="all", users=users, clients=[client])


@contextmanager
def provider(root, *, interactive=False):
    mount = root / "provider"
    mount.mkdir()
    accounts = {}
    certificate(mount, "localhost")
    if not HERD:
        certificate(root, "127.0.0.1")
    (mount / "keepsakes-realm.json").write_text(json.dumps(make_realm(accounts, interactive)))
    # The non-root container needs read access inside this private temporary tree.
    for file in mount.iterdir():
        file.chmod(0o644)
    mount.chmod(0o755)
    if HERD:
        ca = Path.home() / "Library/Application Support/Herd/config/valet/CA/LaravelValetCASelfSigned.pem"
        tls = ssl.create_default_context(cafile=str(ca))
    else:
        tls = ssl.create_default_context(cafile=str(mount / "tls.pem"))
        tls.load_verify_locations(cafile=str(root / "tls.pem"))
    path = "/opt/keycloak/data/import"
    container = subprocess.check_output([
        "docker", "run", "--rm", "-d", "-p", "127.0.0.1:19443:8443" if HERD else "127.0.0.1:29443:8443",
        "-v", f"{mount}:{path}:ro", "--log-driver=none", IMAGE, "start-dev",
        "--import-realm", "--http-enabled=false", "--hostname=" + PROVIDER,
        "--https-certificate-file=" + path + "/tls.pem",
        "--https-certificate-key-file=" + path + "/tls.key",
    ], text=True).strip()
    try:
        with httpx.Client(verify=tls, trust_env=False, timeout=3) as client:
            for i in range(90):
                result = None
                try:
                    result = client.get(ISSUER + "/.well-known/openid-configuration")
                except httpx.TransportError:
                    if i >= 5 and i % 5 == 0:
                        state = subprocess.run(["docker", "inspect", container], capture_output=True)
                        if state.returncode:
                            raise RuntimeError("Lab provider exited") from None
                if result is not None and result.is_success:
                    metadata = result.json()
                    if metadata["issuer"] != ISSUER:
                        raise ValueError("Unexpected issuer")
                    for field in ("token_endpoint", "authorization_endpoint", "jwks_uri", "end_session_endpoint"):
                        if not metadata[field].startswith(ISSUER + "/"):
                            raise ValueError("Unexpected issuer endpoint")
                    yield accounts, tls, metadata
                    return
                time.sleep(1)
            raise RuntimeError("Lab provider did not become ready")
    finally:
        subprocess.run(["docker", "stop", "-t", "5", container], stdout=subprocess.DEVNULL, check=False)
