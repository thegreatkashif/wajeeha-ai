"""Install pinned sherpa-onnx models for voice mode or the optional studio."""

import hashlib
import shutil
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

from voice.neural import ROOT as VOICE
from voice.wake import ROOT as WAKE

MODELS = [
    (VOICE, "tts-models", "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653"),  # pragma: allowlist secret - public archive SHA-256
    (WAKE, "kws-models", "f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a"),  # pragma: allowlist secret - public archive SHA-256
]


def install(models=MODELS):
    Path("data").mkdir(exist_ok=True)
    for root, release, checksum in models:
        if root.is_dir():
            continue
        url = (
            f"https://github.com/k2-fsa/sherpa-onnx/releases/download/{release}/{root.name}.tar.bz2"
        )
        with tempfile.TemporaryDirectory(dir="data") as tmp:
            archive = Path(tmp) / "model.tar.bz2"
            with urlopen(url, timeout=90) as response, archive.open("wb") as out:
                shutil.copyfileobj(response, out)
            with archive.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != checksum:
                    raise ValueError(f"Checksum mismatch for {root.name}")
            with tarfile.open(archive) as tar:
                tar.extractall(tmp, filter="data")
            (Path(tmp) / root.name).rename(root)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--studio", action="store_true")
    if parser.parse_args().studio:
        from voice.studio_voice import ROOT

        install(
            [
                (
                    ROOT,
                    "tts-models",
                    "f4da7c7bd465f7b91e89191487fe90504396a51d6f0bcf94d0787633e2657293",  # pragma: allowlist secret - public archive SHA-256
                )
            ]
        )
    else:
        install()
        from voice.neural import prepare_clips

        prepare_clips()
