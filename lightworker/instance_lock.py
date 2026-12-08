from __future__ import annotations

import os
from pathlib import Path
from typing import BinaryIO


class InstanceLock:
    """Small cross-platform advisory lock for the single active scheduler."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._file: BinaryIO | None = None

    def acquire(self) -> bool:
        if self._file is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            handle = self.path.open("a+b")
        except PermissionError as exc:
            # Windows reports a sharing violation as PermissionError when
            # another process already holds the byte range. Treat it like any
            # other contended lock so a passive scheduler can still start.
            if getattr(exc, "winerror", None) in (32, 33):
                return False
            raise
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._file = handle
        return True

    def release(self) -> None:
        if self._file is None:
            return
        handle = self._file
        self._file = None
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()

    def __enter__(self) -> "InstanceLock":
        if not self.acquire():
            raise RuntimeError(f"Lock is already held: {self.path}")
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.release()
