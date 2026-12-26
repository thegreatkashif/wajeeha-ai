"""Local Linux speech I/O. No microphone access until listen() is called."""

import json
import re
import subprocess
from pathlib import Path

from voice.capture import microphone, utterance


class Listener:
    def __init__(self, directory: Path):
        if not directory.is_dir():
            raise FileNotFoundError(f"Missing Vosk model at {directory}. See README for setup.")
        from vosk import Model, SetLogLevel

        SetLogLevel(-1)
        self.model = Model(str(directory))
        self.pause_ms = 380

    def transcribe(self, pcm: bytes) -> str:
        from vosk import KaldiRecognizer

        decoder = KaldiRecognizer(self.model, 16000)
        parts = []
        for offset in range(0, len(pcm), 8000):
            if decoder.AcceptWaveform(pcm[offset:offset + 8000]):
                parts.append(json.loads(decoder.Result())["text"])
        parts.append(json.loads(decoder.FinalResult())["text"])
        return " ".join(filter(None, parts)).strip()

    def decode_live(self, source, seconds, prefix=b""):
        """Run recognition while the user is speaking, not after the pause."""
        from vosk import KaldiRecognizer

        decoder = KaldiRecognizer(self.model, 16000)
        parts = []

        def feed(frame):
            if decoder.AcceptWaveform(frame):
                parts.append(json.loads(decoder.Result())["text"])

        utterance(source, seconds, prefix, feed=feed, pause_ms=self.pause_ms)
        parts.append(json.loads(decoder.FinalResult())["text"])
        return " ".join(filter(None, parts)).strip()

    def listen(self, seconds: int) -> str:
        with microphone() as source:
            return self.decode_live(source, seconds)


def spoken_reply(answer: str) -> str:
    if "FAILED" in answer:
        return "A step failed. Check the terminal for details."
    if answer.startswith("["):
        if answer.startswith("[memory.remember_fact] Remembered:"):
            return "Got it. I'll remember that."
        if answer == "[memory.forget_fact] Forgotten.":
            return "I've forgotten that."
        return "I've put the result on screen."
    if "```" in answer or len(answer) > 600:
        return "I've put the full answer on screen."
    return re.sub(r"[*_`#]", "", answer).strip()


def speak(answer: str) -> None:
    from voice import neural
    text = spoken_reply(answer)
    try:
        neural.play(text)
        return
    except (ImportError, FileNotFoundError, RuntimeError):
        pass
    subprocess.run(
        ["espeak-ng", "-v", "en+f3", "-s", "165", "--stdin"],
        input=text, text=True, check=True, timeout=90,
    )
