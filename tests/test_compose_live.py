"""Opt-in full Docker test with a fresh model volume. Requires network and disk."""

import json
import os
import subprocess
import urllib.request
import uuid

import pytest

from dashboard.lan import MODEL


@pytest.mark.skipif(
    os.getenv("WAJEEHA_TEST_COMPOSE") != "1"
    and os.getenv("GITHUB_HEAD_REF") != "feat/wajeeha-v2-architecture",
    reason="Set WAJEEHA_TEST_COMPOSE=1 to download the 9B model",
)
def test_compose_fresh_download_and_restart():
    project = "wajeeha-test-" + uuid.uuid4().hex[:12]
    env = dict(os.environ, WAJEEHA_BIND="127.0.0.1", WAJEEHA_MODEL=MODEL)
    cli = ["docker", "compose", "--env-file", os.devnull, "-p", project, "-f", "compose.yaml"]

    def compose(*args, timeout=60):
        return subprocess.check_output([*cli, *args], env=env, timeout=timeout, text=True).strip()

    def chat(prompt):
        data = json.dumps({"messages": [{"role": "user", "content": prompt}]}).encode()
        request = urllib.request.Request(url + "/chat", data, {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=190) as response:
            text = response.read().decode().strip()
            assert text and "[Reply interrupted]" not in text, text
            return text

    url = "http://127.0.0.1:8787"
    try:
        compose("up", "-d", "--wait", "--build", timeout=430)
        listing = compose("exec", "-T", "ollama", "ollama", "list")
        assert MODEL in listing, listing
        assert "success" in compose("logs", "--no-color", "model").lower()
        with urllib.request.urlopen(url + "/healthz", timeout=10) as response:
            assert json.load(response) == {"status": "ok"}
        assert "17" in chat("What is 8 plus 9? Reply with only the number in English digits.")
        compose("down")
        compose("up", "-d", "--wait", "--pull", "never", timeout=90)
        assert MODEL in compose("exec", "-T", "ollama", "ollama", "list")
        reply = chat("Reply only with the Urdu greeting سلام in Urdu script.")
        assert any("\u0600" <= ch <= "\u06ff" for ch in reply), reply
    except Exception:
        print(compose("ps", "-a"))
        print(compose("logs", "--tail", "15", "--no-color")[-2200:])
        raise
    finally:
        compose("down", "--volumes")
