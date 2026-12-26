"""Opt-in headphone mode. Each turn owns its playback cancellation event."""

import asyncio
from collections import deque
from contextvars import ContextVar
import subprocess
import threading
from voice.capture import FRAME, RATE

current: ContextVar[threading.Event | None] = ContextVar("playback", default=None)


def play_command(argv, **kwargs):
    from brain.diagnostics import mark
    mark("audio ready")
    stop = current.get()
    if stop is None:
        return subprocess.run(argv, **kwargs)
    if stop.is_set():
        return
    timeout = kwargs.pop("timeout", 90)
    data = kwargs.pop("input", None)
    kwargs.pop("check", None)
    with subprocess.Popen(argv, stdin=subprocess.PIPE, **kwargs) as child:

        def watch():
            while child.poll() is None:
                if stop.wait(0.04):
                    child.kill()
                    return

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            child.communicate(data, timeout=timeout)
            if child.returncode and not stop.is_set():
                raise subprocess.CalledProcessError(child.returncode, argv)
        finally:
            if child.poll() is None:
                child.kill()
            watcher.join(timeout=0.2)


async def hear(seconds):
    import webrtcvad

    vad = webrtcvad.Vad(3)
    rec = await asyncio.create_subprocess_exec(
        "arecord",
        "-q",
        "-t",
        "raw",
        "-f",
        "S16_LE",
        "-r",
        "16000",
        "-c",
        "1",
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        assert rec.stdout
        recent = deque(maxlen=16)
        voiced = 0
        while True:
            frame = await rec.stdout.readexactly(FRAME)
            recent.append(frame)
            voiced = voiced + 1 if vad.is_speech(frame, RATE) else 0
            if voiced >= 7:
                yield b""
                break
        data = bytearray(b"".join(recent))
        quiet = 0
        for _ in range(seconds * 50):
            frame = await rec.stdout.readexactly(FRAME)
            data.extend(frame)
            quiet = 0 if vad.is_speech(frame, RATE) else quiet + 1
            if quiet >= 20:
                break
        yield bytes(data)
    finally:
        if rec.returncode is None:
            try:
                rec.kill()
            except ProcessLookupError:
                pass
        await rec.communicate()


async def run_interruptible(turn, listener, seconds):
    """Cancel streamed inference and audio before decoding the interruption."""
    stop = threading.Event()
    token = current.set(stop)
    task = asyncio.create_task(turn)
    frames = hear(seconds)
    watch = asyncio.create_task(anext(frames))
    try:
        await asyncio.wait((task, watch), return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            await task
            return ""
        try:
            await watch
        except (OSError, ImportError, asyncio.IncompleteReadError):
            await task
            return ""
        stop.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        pcm = await anext(frames)
        return listener.transcribe(pcm)
    finally:
        stop.set()
        task.cancel()
        watch.cancel()
        await asyncio.gather(task, watch, return_exceptions=True)
        await frames.aclose()
        current.reset(token)
