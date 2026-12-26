"""Integration test using local models, never the system microphone."""
from io import BytesIO
from pathlib import Path
import shutil
import subprocess

import pytest

from voice.neural import ROOT as TTS, render
from voice.session import Listener
from voice.wake import ROOT as KWS, WakeWord

VOSK = Path("data/vosk-model-small-en-us-0.15")


@pytest.mark.skipif(not all(p.is_dir() for p in (TTS, KWS, VOSK)) or not shutil.which("ffmpeg"),
                    reason="requires local voice models and ffmpeg")
def test_wake_filters_unrelated_audio_and_preserves_command():
    def stream(text):
        wav = render(text)
        pcm = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ar", "16000",
             "-f", "s16le", "pipe:1"], input=wav, capture_output=True, check=True,
        ).stdout
        return BytesIO(bytes(96000) + pcm + bytes(160000))

    detector = WakeWord()
    with pytest.raises(OSError, match="stream ended"):
        detector.capture(stream("Hey would you help me?"), 3, lambda: pytest.fail("False wake"))
    events = []
    listener = Listener(VOSK)
    command = detector.capture(stream("Hey Wajeeha, what time is it?"), 3,
                               lambda: events.append(1), listener)
    assert events == [1]
    assert command == "what time is it"
    assert detector.capture(stream("Hey Wajeeha, switch to chat."), 3,
                            lambda: None, listener) == "switch to chat"
