"""Pictures that go with a message to an agent: a screenshot, a mock-up, an error dialog.

The app hands over the bytes, and Core keeps a private copy, because the agent CLI reads the
picture from a file when its turn starts. A picture is named by its content, so the same one is
kept once. Copies go after `KEPT_DAYS`; the user's own file is never touched.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import time
from pathlib import Path

from pydantic import Field

from jamnik import store
from jamnik.ir import Model

MAX_BYTES = 10_000_000
MAX_PER_MESSAGE = 8
KEPT_DAYS = 30
_KINDS = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF8", "gif"))
_ID = re.compile(r"^[0-9a-f]{32}\.(?:png|jpg|gif|webp)$")


class AttachmentRefused(Exception):
    pass


class Attachment(Model):
    id: str = Field(description="What `runs.start` and `runs.reply` take in `images`")
    bytes: int


def _folder() -> Path:
    return store.db_path().parent / "attachments"


def _kind(data: bytes) -> str | None:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return next((kind for start, kind in _KINDS if data.startswith(start)), None)


def keep(encoded: str) -> Attachment:
    """Store a picture given as base64. What it is comes from its content, not from a name."""
    try:
        data = base64.b64decode(encoded, validate=True)
    except binascii.Error as e:
        raise AttachmentRefused("the picture did not arrive whole; add it again") from e
    if len(data) > MAX_BYTES:
        raise AttachmentRefused(f"a picture can have up to {MAX_BYTES // 1_000_000} MB")
    if (kind := _kind(data)) is None:
        raise AttachmentRefused("only PNG, JPEG, GIF, and WebP pictures can be attached")
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    for old in folder.iterdir():
        if old.stat().st_mtime < time.time() - KEPT_DAYS * 86_400:
            old.unlink(missing_ok=True)
    name = f"{hashlib.sha256(data).hexdigest()[:32]}.{kind}"
    path = folder / name
    path.touch(mode=0o600)
    path.write_bytes(data)
    return Attachment(id=name, bytes=len(data))


def paths(ids: list[str]) -> list[str]:
    """The files behind `ids`. Only pictures `keep` stored are ever handed to an agent."""
    if len(ids) > MAX_PER_MESSAGE:
        raise AttachmentRefused(f"a message can have up to {MAX_PER_MESSAGE} pictures")
    found = [_folder() / i for i in ids if _ID.match(i)]
    if len(found) != len(ids) or not all(p.is_file() for p in found):
        raise AttachmentRefused("a picture is not kept any more; add it again")
    return [str(p) for p in found]
