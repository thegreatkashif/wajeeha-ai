"""One private model process per voice session. No listener or shared socket."""

import atexit
from contextlib import suppress
import os
import struct
import subprocess
import threading
from voice import bilingual as b

_lock = threading.Lock()
_worker = None
_key = None


def binary():
    return b.ROOT / ("wajeeha-speaker-vulkan" if b.accelerated() else "wajeeha-speaker")


def close():
    global _worker
    if _worker is not None:
        _worker.kill()
        _worker.wait()
        with suppress(OSError):
            _worker.stdin.close()
        _worker.stdout.close()
        _worker = None


atexit.register(close)


def _start(path):
    global _worker, _key
    files = (path, b.ROOT / b.MODEL, b.ROOT / b.CODEC)
    key = [(f, f.stat().st_mtime_ns) for f in files]
    if not _worker or _worker.poll() is not None or key != _key:
        close()
        _worker = subprocess.Popen(
            [*files, "Vulkan0" if b.accelerated() else "CPU"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "GGML_VK_DISABLE_F16": "1"},
        )
        _key = key


def preload():
    """Spawn during microphone initialization. The native process loads before reading stdin."""
    path = binary()
    if path.is_file():
        with _lock, suppress(OSError):
            _start(path)


def _watch(worker, stop, done):
    # Do not leave a cancelled answer occupying the GPU for another 10 seconds.
    while not done.wait(0.05):
        if stop.is_set():
            worker.kill()
            return


def render(text, example, lang):
    from voice.interrupt import current

    stop = current.get()
    path = binary()
    if not path.is_file():
        return None
    parts = (text, example.transcript.encode(), example.codes)
    payload = struct.pack("=4I", {"mixed": 0, "en": 1, "ur": 2}[lang], *map(len, parts)) + b"".join(
        parts
    )
    with _lock:
        try:
            if stop and stop.is_set():
                raise InterruptedError("Speech cancelled")
            _start(path)
            done = threading.Event()
            watcher = None
            if stop:
                watcher = threading.Thread(target=_watch, args=(_worker, stop, done), daemon=True)
                watcher.start()
            timer = threading.Timer(240, _worker.kill)
            timer.daemon = True
            timer.start()
            try:
                _worker.stdin.write(payload)
                _worker.stdin.flush()
                (size,) = struct.unpack("=I", _worker.stdout.read(4))
                if not 2444 <= size <= 32 * 1024 * 1024:
                    raise ValueError("Invalid WAV length")
                data = _worker.stdout.read(size)
                if len(data) != size or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
                    raise ValueError("Invalid WAV payload")
                return data
            finally:
                done.set()
                if watcher:
                    watcher.join()
                timer.cancel()
        except (OSError, ValueError, struct.error):
            close()
            if stop and stop.is_set():
                raise InterruptedError("Speech cancelled")
            return None
