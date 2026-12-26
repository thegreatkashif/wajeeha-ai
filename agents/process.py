"""Bound the lifetime and retained output of subprocess groups."""

import asyncio
import os
import signal
from pathlib import Path


async def bounded(argv: list[str], root: Path, timeout: float, limit: int) -> str:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=root,
        start_new_session=True,
        stdin=asyncio.subprocess.DEVNULL,
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    assert proc.stdout
    output = bytearray()
    status = ""
    try:
        async with asyncio.timeout(timeout):
            while chunk := await proc.stdout.read(8192):
                output.extend(chunk)
                if len(output) > limit:
                    status = "Output truncated. Command stopped."
                    break
            if not status:
                await proc.wait()
    except TimeoutError:
        status = "Command timed out."
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await proc.communicate()
    text = output[:limit].decode(errors="replace")
    if status:
        return f"{text}\n{status}"
    if proc.returncode or not text.strip():
        return f"{text}\n(command exited {proc.returncode})"
    return text
