"""Explicit CPU installation for the native Linux voice studio."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.request import urlopen
from voice.bilingual import ROOT, MODEL, CODEC
from voice.samples import folder, create

REV = "c86095415d1b5d7983f8892799e0992a9dbce5e9"  # pragma: allowlist secret - public Git commit ID
WEIGHTS = "017094167b5c9ed565a5076ac9b3b93c5ecf5c73"  # pragma: allowlist secret - public Git commit ID
DIGESTS = {
    MODEL: "4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6",  # pragma: allowlist secret - SHA256
    CODEC: "988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d",  # pragma: allowlist secret - SHA256
}


def verified(path, digest):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == digest


def install():
    ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        for name, digest in DIGESTS.items():
            target = ROOT / name
            if target.is_file() and verified(target, digest):
                continue
            print("Downloading", name, flush=True)
            url = f"https://huggingface.co/Serveurperso/OmniVoice-GGUF/resolve/{WEIGHTS}/{name}"
            with urlopen(url, timeout=180) as response, (work / name).open("wb") as f:
                shutil.copyfileobj(response, f)
            if not verified(work / name, digest):
                raise ValueError("Model checksum mismatch")
            (work / name).replace(target)
        src = work / "src"

        def command(*args):
            subprocess.run(args, cwd=src, check=True)

        src.mkdir()
        command("git", "init", "-q")
        command(
            "git", "fetch", "--depth=1", "https://github.com/ServeurpersoCom/omnivoice.cpp.git", REV
        )
        command("git", "checkout", "--detach", REV)
        command("git", "submodule", "update", "--init", "--depth", "1")
        command(
            "cmake",
            "-S",
            ".",
            "-B",
            "build",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DBUILD_SHARED_LIBS=OFF",
        )
        binaries = ["omnivoice-tts", "omnivoice-codec"]
        command("cmake", "--build", "build", "-j", "4", "--target", *binaries)
        for name in binaries:
            (src / "build" / name).replace(ROOT / name)
        shutil.copyfile(src / "LICENSE", ROOT / "LICENSE.omnivoice.cpp")
    create(folder())


if __name__ == "__main__":
    install()
