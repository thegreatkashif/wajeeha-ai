"""Offline, versioned encrypted snapshots. Restore to an isolated directory."""

import base64
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import zipfile

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


def cipher(password: str, salt: bytes):
    if len(password) < 12:
        raise ValueError("Use at least 12 characters")
    key = Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(password.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def snapshot(db: Path, config: Path, folder: Path, password: str) -> Path:
    folder.mkdir(mode=0o700, exist_ok=True, parents=True)
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for file in sorted(set([db, *db.parent.glob("*.sqlite3")])):
            if not file.exists() or file.is_symlink():
                continue
            dest = Path(tmp) / file.name
            src = sqlite3.connect(file)
            copy = sqlite3.connect(dest)
            try:
                src.backup(copy)
            finally:
                src.close()
                copy.close()
            z.write(dest, file.name)
        z.write(config, "config.yaml")
        z.writestr("manifest.json", json.dumps(z.namelist()))
    salt = os.urandom(16)
    data = salt + cipher(password, salt).encrypt(buf.getvalue())
    path = folder / f"{time.time_ns()}.backup"
    with path.open("xb") as out:
        out.write(data)
    return path


def restore(path: Path, dest: Path, password: str):
    data = path.read_bytes()
    raw = cipher(password, data[:16]).decrypt(data[16:])
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError("Restore requires a new directory")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp, zipfile.ZipFile(io.BytesIO(raw)) as z:
        for name in json.loads(z.read("manifest.json")):
            if Path(name).name != name or name in (".", ".."):
                raise ValueError("Invalid snapshot path")
            target = Path(tmp) / name
            target.write_bytes(z.read(name))
            if name != "config.yaml":
                con = sqlite3.connect(target)
                try:
                    if con.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                        raise ValueError("Damaged database")
                finally:
                    con.close()
        Path(tmp).rename(dest)


def daily(db, config, folder):
    """Opt-in startup backup using an OS keyring passphrase."""
    import keyring

    if any(time.time() - f.stat().st_mtime < 86400 for f in folder.glob("*.backup")):
        return
    password = keyring.get_password("wajeeha", "backup")
    if not password:
        raise RuntimeError(
            "Set keyring service wajeeha, account backup before enabling daily backups"
        )
    snapshot(db, config, folder, password)
