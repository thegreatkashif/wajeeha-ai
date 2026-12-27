"""Local recognition and script-aware speech for English and Urdu."""

from pathlib import Path
import re
from voice.capture import utterance, microphone


class WhisperListener:
    def __init__(self, directory: Path, language: str):
        from faster_whisper import WhisperModel

        if not (directory / "model.bin").is_file():
            raise FileNotFoundError("Local multilingual model unavailable")
        self.model = WhisperModel(
            str(directory), device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True
        )
        self.language = None if language == "auto" else language
        self.pause_ms = 550

    def transcribe(self, pcm):
        import numpy as np

        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        if not samples.size or np.max(np.abs(samples)) < 0.005:
            return ""
        options = dict(
            beam_size=2,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 420},
            temperature=0.0,
        )
        parts, info = self.model.transcribe(samples, language=self.language, **options)
        # Short spoken Urdu can be classified as Hindi. Decode in Urdu script
        # before consuming Whisper's lazy segment iterator.
        if self.language is None and info.language == "hi":
            parts, _ = self.model.transcribe(samples, language="ur", **options)
        return " ".join(s.text.strip() for s in parts if s.no_speech_prob < 0.65).strip()

    def decode_live(self, source, seconds, prefix=b""):
        return self.transcribe(utterance(source, seconds, prefix, pause_ms=self.pause_ms))

    def listen(self, seconds):
        with microphone() as source:
            pcm = utterance(source, seconds, pause_ms=self.pause_ms)
        return self.transcribe(pcm)


def segments(text):
    for part in re.split(r"([\u0600-\u06ff][\u0600-\u06ff\s،۔؟]*)", text):
        if part.strip():
            yield ("ur" if re.search(r"[\u0600-\u06ff]", part) else "en"), part.strip()
