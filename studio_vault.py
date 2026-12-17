"""Authenticated encryption for the complete settings file, including endpoint bindings."""
import os
from pathlib import Path
import stat

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

MAGIC = b"VNS1\n"


def cipher(create):
    # Keep the master key outside the data directory by default. All writers
    # run under the settings lock. Never replace a lost key on an encrypted read.
    path = Path(os.environ.get("VNS_KEY_FILE", "~/.config/visual-novel-studio/master.key")).expanduser()
    try:
        if create and not path.exists():
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pass
            else:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(Fernet.generate_key())
                    stream.flush()
                    os.fsync(stream.fileno())
                fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            meta = os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid() or meta.st_mode & 0o077:
                raise ValueError
            key = stream.read(45)
            if len(key) != 44:
                raise ValueError
            return Fernet(key)
    except (OSError, ValueError):
        raise HTTPException(500, "Cannot access Studio master key. Check VNS_KEY_FILE and mode 600.") from None


def seal(raw):
    return MAGIC + cipher(True).encrypt(raw)


def unseal(raw):
    try:
        return cipher(False).decrypt(raw[len(MAGIC):])
    except InvalidToken:
        raise HTTPException(500, "Cannot decrypt settings. Restore the matching master key and settings file.") from None
