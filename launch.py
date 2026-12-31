"""Start the configured local viewers and library together."""
from contextlib import contextmanager
from pathlib import Path
import os
import signal
import subprocess
import sys
import time
import webbrowser

from app import settings, CATALOG, HOST, PORT, read_catalog, viewer_online

HOME = f"http://{HOST}:{PORT}/"


def command(root, card):
    # Only trusted, local gateway scripts are launchable. No shell interpolation.
    relative = Path(card["gateway"])
    gateway = (root / relative).resolve()
    if gateway.name != "gateway.py" or not gateway.is_relative_to(root.resolve()):
        raise ValueError("Expected a gateway.py under the catalog directory")
    interpreter = root / card["python"]
    if (not interpreter.parent.resolve().is_relative_to(root.resolve())
            or interpreter.name not in {"python", "python3"}):
        raise ValueError("Expected a local virtual environment")
    args = card.get("args", [])
    if not isinstance(args, list) or any(not a.isidentifier() for a in args):
        raise ValueError("Invalid gateway mode")
    return [str(interpreter), str(gateway), *args]


def wait_ready(process, port):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        if viewer_online(port):
            return
        time.sleep(.15)
    raise RuntimeError(f"Service on port {port} did not start")


@contextmanager
def services(cards, root):
    owned = []
    try:
        for card in cards:
            port = card["port"]
            if viewer_online(port) or not card.get("gateway"):
                continue
            child = subprocess.Popen(command(root, card), cwd=root, start_new_session=True)
            owned.append(child)
            wait_ready(child, port)
        if not viewer_online(PORT):
            child = subprocess.Popen([sys.executable, str(Path(__file__).with_name("app.py"))],
                                     start_new_session=True)
            owned.append(child)
            wait_ready(child, PORT)
        yield owned
    finally:
        for child in reversed(owned):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def main():
    if os.path.lexists(CATALOG.parent / "identity/library-lock"):
        raise SystemExit("Library lock enabled. Open https://keepsakes.test/ instead.")
    if settings.cloud:
        raise SystemExit("Use app.py for cloud mode")
    os.umask(0o077)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with services(read_catalog(CATALOG, counts=False), CATALOG.parent) as owned:
        print(f"Library ready at {HOME}", flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(HOME)
        if owned:
            print("Ctrl+C stops only services started by this command.", flush=True)
            while all(child.poll() is None for child in owned):
                time.sleep(1)
            raise RuntimeError("A managed service stopped unexpectedly")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
