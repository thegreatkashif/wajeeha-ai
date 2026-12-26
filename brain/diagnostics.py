"""Local diagnostics. Never record prompt content or audio."""

import contextvars
import os
from pathlib import Path
import shutil
import subprocess
import time
import httpx

clock = contextvars.ContextVar("clock", default=None)


class Timing:
    def __init__(self) -> None:
        self.start = time.perf_counter()
        self.marks: dict[str, float] = {}

    def mark(self, label):
        self.marks.setdefault(label, round(1000 * (time.perf_counter() - self.start), 1))

    def report(self):
        return " · ".join(f"{key} {value} ms" for key, value in self.marks.items())


def mark(label):
    timer = clock.get()
    if timer:
        timer.mark(label)


def health(config):
    from voice.neural import ROOT as tts
    from voice.wake import ROOT as kws

    results = {}
    for executable in [
        "arecord",
        "aplay",
        "espeak-ng",
        "ffmpeg",
        "bwrap",
        "prlimit",
        "tesseract",
        "notify-send",
    ]:
        results[executable] = "ready" if shutil.which(executable) else "missing"
    from importlib.util import find_spec

    if find_spec("tesserocr") and Path("/usr/share/tesseract/tessdata/eng.traineddata").exists():
        results["tesseract"] = "ready (Python backend)"
    for name, path in {
        "English": Path("data/vosk-model-small-en-us-0.15/am/final.mdl"),
        "Urdu": Path("data/whisper-large-v3/model.bin"),
        "Kokoro": tts / "model.int8.onnx",
        "Wake": kws / "tokens.txt",
    }.items():
        results[name] = "ready" if path.is_file() else "missing"
    results["CPU threads"] = str(os.cpu_count())
    results["Free disk"] = f"{shutil.disk_usage('.').free / 2**30:.1f} GiB"
    if Path("/proc/meminfo").is_file():
        mem = {
            line.split(":")[0]: int(line.split()[1])
            for line in Path("/proc/meminfo").read_text().splitlines()
        }
        results["RAM"] = (
            f"{mem['MemAvailable'] / 2**20:.1f} GiB available of {mem['MemTotal'] / 2**20:.1f}"
        )
    try:
        info = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free,memory.total", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            check=True,
            timeout=2,
        )
        results["NVIDIA VRAM free / total"] = info.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        results["NVIDIA VRAM"] = "unavailable, CPU mode"
    cfg = config.llm.providers["ollama"]
    from urllib.parse import urlsplit

    base = cfg.base_url or "http://localhost:11434"
    results["Ollama"] = "non-local check skipped"
    if urlsplit(base).hostname in {"localhost", "127.0.0.1", "::1"}:
        try:
            with httpx.Client(timeout=2, trust_env=False) as client:
                response = client.get(base.rstrip("/") + "/api/tags")
                response.raise_for_status()
                names = {m["name"] for m in response.json()["models"]}
                results["Ollama"] = (
                    "configured model present" if cfg.model in names else "model missing"
                )
        except (httpx.HTTPError, ValueError, KeyError):
            results["Ollama"] = "unavailable"
    return results
