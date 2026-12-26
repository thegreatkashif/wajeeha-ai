"""Same-account stop endpoint for talk sessions. No network listener."""

from contextlib import contextmanager
import os
from pathlib import Path
import signal
import socket
import threading


@contextmanager
def endpoint(root=Path("data/control")):
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        raise PermissionError("Invalid control directory")
    root.chmod(0o700)
    path = root / f"{os.getpid()}.sock"
    path.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as listener:
        listener.bind(str(path))
        listener.settimeout(0.2)
        done = threading.Event()

        def watch():
            while not done.is_set():
                try:
                    if listener.recv(32) == b"stop" and not done.is_set():
                        os.kill(os.getpid(), signal.SIGINT)
                        break
                except TimeoutError:
                    continue

        worker = threading.Thread(target=watch, daemon=True)
        worker.start()
        try:
            yield
        finally:
            done.set()
            worker.join()
            path.unlink(missing_ok=True)


def stop_all(root=Path("data/control")):
    count = 0
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        for path in root.glob("*.sock"):
            try:
                client.sendto(b"stop", str(path))
                count += 1
            except (ConnectionRefusedError, FileNotFoundError):
                continue
    return count
