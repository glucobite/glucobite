"""Deterministic artifact writes hardened for a synchronised OneDrive tree."""

from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import time
from typing import Mapping


def canonical_json(value: Mapping) -> bytes:
    """Stable UTF-8 JSON with sorted keys and LF line endings."""

    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def sha256_hex(payload: bytes) -> str:
    return sha256(payload).hexdigest().upper()


def verified_atomic_write(path: Path, payload: bytes) -> None:
    """Write, fsync, replace and read back; retry transient OneDrive locks."""

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == payload:
        return
    temporary = path.with_name(f".{path.name}.codex-tmp")
    backup = path.with_name(f".{path.name}.prewrite-bak")
    with temporary.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    if temporary.read_bytes() != payload:
        raise OSError(f"temporary write verification failed: {temporary}")
    had_original = path.exists()
    if had_original:
        shutil.copy2(path, backup)
    last_error: OSError | None = None
    for attempt in range(8):
        try:
            os.replace(temporary, path)
            last_error = None
            break
        except OSError as exc:
            last_error = exc
            time.sleep(0.1 * (attempt + 1))
    if last_error is not None:
        raise last_error
    if path.read_bytes() != payload:
        if had_original and backup.exists():
            os.replace(backup, path)
        raise OSError(f"final write verification failed: {path}")
    if backup.exists():
        try:
            backup.unlink()
        except OSError:
            # A harmless verified backup is preferable to fighting a sync lock.
            pass
