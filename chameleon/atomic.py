"""Same-directory replacement for settings, game files and disposable caches."""
from contextlib import contextmanager
import logging
import os
from pathlib import Path
import tempfile
import time
from typing import IO, Iterator


@contextmanager
def atomic_output(path: Path, *, retries: int = 0) -> Iterator[IO[bytes]]:
    """Publish only after a successful write and close, including late disk-full errors."""
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp")
    tmp = Path(stream.name)
    try:
        with stream:
            yield stream.file
        for attempt in range(retries + 1):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == retries:
                    raise
                time.sleep(0.1)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError as exc:
            logging.getLogger("Chameleon").warning("Temporary file cleanup failed: %s", exc)


def atomic_write(path: Path, data: bytes) -> None:
    with atomic_output(path) as output:
        output.write(data)
