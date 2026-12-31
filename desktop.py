"""macOS login supervisor for an already provisioned private Herd library."""
import json
import os
from pathlib import Path
import plistlib
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time

import httpx

BASE = Path(__file__).resolve().parent
ROOT = Path.home() / "InstanceKeepsakes"
LABEL = "local.keepsakes.desktop"
NAME = "keepsakes-identity"
DATABASE = "keepsakes-db"
VOLUME = "keepsakes-pg17"
NETWORK = "keepsakes-private"
IDENTITY_PORT = 19446
GATEWAY_PORT = 19445
DOCKER = "/usr/local/bin/docker"


def agent():
    return dict(Label=LABEL, ProgramArguments=[sys.executable, str(BASE / "desktop.py")],
                WorkingDirectory=str(BASE), RunAtLoad=True, KeepAlive=True, ThrottleInterval=30,
                ProcessType="Background", ExitTimeOut=30,
                EnvironmentVariables={"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                                      "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"},
                StandardOutPath=str(ROOT / "desktop.log"), StandardErrorPath=str(ROOT / "desktop-errors.log"))


def install():
    folder = Path.home() / "Library/LaunchAgents"
    folder.mkdir(exist_ok=True, parents=True)
    target = folder / (LABEL + ".plist")
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as file:
        plistlib.dump(agent(), file)
    os.replace(file.name, target)
    print(target)


def listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def identity_ready():
    if not (ROOT / "herd-issuer.pem").is_file():
        raise ValueError("Missing enrolled identity")
    inspection = subprocess.run([DOCKER, "inspect", "--type=container", DATABASE, NAME],
                                capture_output=True, timeout=12, check=True)
    database, container = json.loads(inspection.stdout)
    for service in (database, container):
        if service["HostConfig"]["NetworkMode"] != NETWORK:
            raise ValueError("Unexpected network")
    ports = container["HostConfig"]["PortBindings"]
    mounts = {m["Destination"]: m.get("Name") for m in database["Mounts"] if m["Type"] == "volume"}
    if (ports != {"8443/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(IDENTITY_PORT)}]}
            or database["HostConfig"]["PortBindings"]
            or mounts.get("/var/lib/postgresql/data") != VOLUME):
        raise ValueError("Unexpected identity container configuration")
    for service in (database, container):
        if not service["State"]["Running"]:
            subprocess.run([DOCKER, "start", service["Id"]], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True, timeout=45)
            return False
        if service is database and service["State"].get("Health", {}).get("Status") != "healthy":
            return False
    if not listening(IDENTITY_PORT):
        return False
    ca = Path.home() / "Library/Application Support/Herd/config/valet/CA/LaravelValetCASelfSigned.pem"
    with httpx.Client(verify=ssl.create_default_context(cafile=str(ca)), trust_env=False, timeout=5) as client:
        url = "https://keepsakes-id.test/realms/keepsakes"
        result = client.get(url + "/.well-known/openid-configuration")
        return result.is_success and result.json().get("issuer") == url


def start_missing(children, name, ports, command):
    child = children.get(name)
    if child is not None and child.poll() is None:
        return
    if not all(listening(port) for port in ports):
        children[name] = subprocess.Popen([sys.executable, *command], cwd=BASE)


def main():
    from app import CATALOG, PORT, read_catalog, settings
    if settings.cloud or CATALOG != (ROOT / "library.toml").resolve():
        raise SystemExit("Desktop requires the private local catalog")
    ports = [PORT]
    if not os.path.lexists(ROOT / "identity/library-lock"):
        ports.extend(c["port"] for c in read_catalog(CATALOG, counts=False))
    children = {}
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    builtin = (ROOT / "identity" / "use-builtin").exists()
    for application in (("Herd",) if builtin else ("Herd", "Docker")):
        subprocess.run(["/usr/bin/open", "-gj", "-a", application], check=False)
    previous = None
    try:
        while True:
            if not os.path.lexists(ROOT / "identity/library-lock"):
                start_missing(children, "library", ports, ["launch.py", "--no-browser"])
            try:
                ready = builtin or identity_ready()
                if ready:
                    start_missing(children, "gateway", [GATEWAY_PORT], ["herd_view.py"] + (["--builtin"] if builtin else []))
                state = "Identity ready" if ready else "Waiting for identity"
            except (OSError, ValueError, subprocess.SubprocessError, httpx.HTTPError) as error:
                state = "Waiting for identity or Docker: " + type(error).__name__
            if state != previous:
                print(state, flush=True)
                previous = state
            time.sleep(15)
    finally:
        for child in reversed(list(children.values())):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["--install"]:
        install()
    else:
        main()
