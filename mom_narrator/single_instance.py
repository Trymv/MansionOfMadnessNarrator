"""Makes sure only one copy of the app runs: two copies would both react to every key."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import IO, Optional

LOCK_FILE_NAME = "app.lock"

# Kept open for the app's lifetime: the operating system releases the lock when the process ends,
# even after a crash, so a stale lock file never blocks the next start.
_lock_file: Optional[IO] = None


def _try_lock(lock_file: IO) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt

            # msvcrt locks bytes from the current position, so every copy must lock the same byte.
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def acquire_single_instance_lock(settings_directory: Path) -> bool:
    """Returns False when another copy of the app already holds the lock."""
    global _lock_file
    settings_directory.mkdir(parents=True, exist_ok=True)
    lock_file = open(settings_directory / LOCK_FILE_NAME, "a+")  # noqa: SIM115 - must stay open while the app runs
    if not _try_lock(lock_file):
        lock_file.close()
        return False
    _lock_file = lock_file
    return True
