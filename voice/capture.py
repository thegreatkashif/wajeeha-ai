"""Shared audio capture for push-to-talk and wake mode."""
from contextlib import contextmanager
import subprocess

RATE = 16000
FRAME = 640  # 20 ms at 16 kHz, signed 16-bit mono


@contextmanager
def microphone():
    args = ["arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1"]
    with subprocess.Popen(args, stdout=subprocess.PIPE) as mic:
        try:
            yield mic.stdout
        finally:
            mic.terminate()
            try:
                mic.wait(timeout=2)
            except subprocess.TimeoutExpired:
                mic.kill()


def utterance(source, seconds: int, prefix: bytes = b"", vad=None, feed=None, pause_ms=380) -> bytes:
    """Stop on a sustained pause, subject to a strict upper bound.

    A wake-word tail in the pre-roll must not start the silence timer.
    """
    if vad is None:
        import webrtcvad
        vad = webrtcvad.Vad(2)
    audio = bytearray(prefix)
    if feed and prefix:
        feed(prefix)
    voiced = quiet = 0
    for _ in range(seconds * 50):
        frame = source.read(FRAME)
        if len(frame) != FRAME:
            raise OSError("Microphone disconnected during recording.")
        audio.extend(frame)
        if feed:
            feed(frame)
        if vad.is_speech(frame, RATE):
            voiced += 1
            quiet = 0
        else:
            quiet += 1
            if voiced >= 5 and quiet * 20 >= pause_ms:
                break
    from brain.diagnostics import mark
    mark("speech end")
    return bytes(audio)
