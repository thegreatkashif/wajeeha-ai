"""Exercise the packaged server when a Docker daemon is available."""

import shutil
import subprocess
import time
import urllib.request
import uuid

import pytest


@pytest.mark.skipif(not shutil.which("docker"), reason="Docker CLI unavailable")
def test_container():
    def docker(*args):
        return subprocess.check_output(["docker", *args], text=True, timeout=240).strip()

    if subprocess.run(["docker", "info"], capture_output=True, timeout=15).returncode:
        pytest.skip("Docker daemon unavailable")
    docker("compose", "config", "-q")
    tag = "wajeeha-test:" + uuid.uuid4().hex
    docker("build", "-t", tag, ".")
    try:
        container = docker(
            "run", "-d", "--read-only", "--cap-drop", "ALL", "-p", "127.0.0.1::8787", tag
        )
        try:
            url = "http://" + docker("port", container, "8787/tcp")
            for _ in range(30):
                try:
                    with urllib.request.urlopen(url + "/healthz", timeout=2) as response:
                        assert response.status == 200
                    break
                except OSError:
                    time.sleep(0.5)
            else:
                pytest.fail(docker("logs", container))
            with urllib.request.urlopen(url, timeout=2) as response:
                assert b"Wajeeha" in response.read()
            docker("exec", container, "python", "-c", "import os; assert os.getuid()==10001")
        finally:
            docker("rm", "-f", container)
    finally:
        docker("image", "rm", tag)
