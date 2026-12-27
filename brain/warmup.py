"""Preload the selected local model while the owner types or speaks."""

import json
import threading
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def start(provider):
    base = provider.base_url or "http://localhost:11434"
    if urlsplit(base).hostname not in ("localhost", "127.0.0.1", "::1"):
        return
    payload = json.dumps({"model": provider.model, "keep_alive": "15m", "stream": False}).encode()

    def load():
        try:
            req = Request(
                base.rstrip("/") + "/api/generate", payload, {"Content-Type": "application/json"}
            )
            with urlopen(req, timeout=90) as response:
                response.read()
        except (OSError, ValueError):
            # The normal provider reports connection errors on demand.
            pass

    threading.Thread(target=load, daemon=True, name="ollama-preload").start()
