"""Install the two pinned sherpa-onnx model archives for voice mode."""
import hashlib
import shutil
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

from voice.neural import ROOT as VOICE
from voice.wake import ROOT as WAKE

MODELS = [
    (VOICE, "tts-models", "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653"),
    (WAKE, "kws-models", "f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a"),
]


def install():
    Path("data").mkdir(exist_ok=True)
    for root, release, checksum in MODELS:
        if root.is_dir():
            continue
        url = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/{release}/{root.name}.tar.bz2"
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
    install()
    from voice.neural import prepare_clips
    prepare_clips()
