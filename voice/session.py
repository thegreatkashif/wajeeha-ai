"""Local Linux speech I/O. No microphone access until listen() is called."""

import json
import re
from voice.interrupt import play_command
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
        if answer.startswith("[organizer.add] Saved "):
            return answer.split("] ",1)[1].replace("#","number ")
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
    from config.settings import get_config
    from voice.multilingual import segments
    from voice.optional_clone import try_clone
    from voice.studio_voice import active, play
    from voice.interrupt import current
    stop = current.get()
    if stop and stop.is_set():
        return
    selected = active()
    if play(text) or (stop and stop.is_set()):
        return
    if selected is not None:
        raise RuntimeError("The selected voice is unavailable. Check Voice Studio.")
    if re.search(r"[\u0600-\u06ff]", text):
        for language, phrase in segments(text):
            play_command(["espeak-ng", "-v", language, "--stdin"], input=phrase,
                           text=True, check=True, timeout=90)
        return
    if try_clone(text, get_config().voice):
        return
    try:
        neural.play(text)
        return
    except (ImportError, FileNotFoundError, RuntimeError):
        pass
    play_command(
        ["espeak-ng", "-v", "en+f3", "-s", "165", "--stdin"],
        input=text, text=True, check=True, timeout=90,
    )
