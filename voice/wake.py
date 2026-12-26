"""Stream microphone audio locally until the wake phrase, then take one turn."""
from collections import deque
import select
import sys
from pathlib import Path
from voice.capture import RATE, microphone, utterance

ROOT = Path("data/sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01")
CHUNK = 800  # 50 ms of mono audio


class WakeWord:
    def __init__(self):
        import sherpa_onnx as s

        if not (ROOT / "tokens.txt").is_file():
            raise FileNotFoundError("Run python -m voice.setup_models first.")
        models = {part: str(ROOT / f"{part}-epoch-12-avg-2-chunk-16-left-64.int8.onnx")
                  for part in ("encoder", "decoder", "joiner")}
        self.detector = s.KeywordSpotter(
            tokens=str(ROOT / "tokens.txt"), **models,
            keywords_file=str(Path(__file__).with_name("keywords.txt")),
            max_active_paths=10, keywords_score=2, keywords_threshold=0.08,
        )

    def capture(self, source, seconds, on_wake, listener=None, keyboard=None):
        import numpy as np

        stream = self.detector.create_stream()
        recent = deque(maxlen=11)
        quiet = 20
        while True:
            if keyboard and select.select([keyboard], [], [], 0)[0]:
                line = keyboard.readline()
                if not line or line.strip().lower() in {"", "/chat"}:
                    return "/chat"
                if line.strip() == "/quit":
                    return "/quit"
            chunk = source.read(2 * CHUNK)
            if len(chunk) != 2 * CHUNK:
                raise OSError("Microphone stream ended.")
            recent.append(chunk)
            samples = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768
            if np.sqrt(np.mean(samples ** 2)) < 0.0015:
                quiet += 1
                if quiet == 20:
                    stream = self.detector.create_stream()
                if quiet >= 20:
                    continue
            else:
                if quiet >= 20 and len(recent) > 1:
                    previous = np.frombuffer(recent[-2], dtype="<i2").astype(np.float32)
                    stream.accept_waveform(RATE, previous / 32768)
                quiet = 0
            stream.accept_waveform(RATE, samples)
            while self.detector.is_ready(stream):
                self.detector.decode_stream(stream)
                # Preserve the start of a command spoken
                # immediately after the wake phrase.
                times = self.detector.timestamps(stream)
                if times:
                    on_wake()
                    if listener:
                        return listener.decode_live(source, seconds, b"".join(recent))
                    return utterance(source, seconds, b"".join(recent))

    def listen(self, seconds, on_wake, listener):
        with microphone() as source:
            return self.capture(source, seconds, on_wake, listener, sys.stdin if sys.stdin.isatty() else None)
