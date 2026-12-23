"""A temporary folder for the checking tools. Python 3.9's own one fails when a program still holds a file in it."""
from __future__ import annotations

import contextlib
import shutil
import tempfile
from typing import Iterator


@contextlib.contextmanager
def temporary_folder() -> Iterator[str]:
    folder = tempfile.mkdtemp(prefix="mom-narrator-check-")
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)
