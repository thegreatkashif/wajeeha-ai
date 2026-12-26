"""Linux user, PID, mount and network namespaces. Never fall back to a host shell."""

import shutil
from pathlib import Path


def command(root: Path, script: str, memory_mb: int, cpu_seconds: int) -> list[str]:
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    limit = shutil.which("prlimit", path="/usr/bin:/bin")
    if not bwrap or not limit:
        raise RuntimeError("Install bubblewrap and util-linux to enable sandboxed commands.")
    if root == Path("/") or root == Path.home() or root in Path.cwd().parents or root == Path.cwd():
        raise ValueError("Use a dedicated workspace directory")
    return [
        bwrap,
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--setenv",
        "HOME",
        "/tmp",
        "--bind",
        str(root),
        "/work",
        "--chdir",
        "/work",
        limit,
        f"--as={memory_mb * 1024**2}",
        f"--cpu={cpu_seconds}",
        "--nproc=256",
        "--fsize=67108864",
        "--",
        "/bin/sh",
        "-c",
        script,
    ]
