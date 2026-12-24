"""Locks between parts of the application that must not run at the same time.

They are locks on files, so they hold between threads and between processes: the web app and a
command can run side by side. The system releases them when a process ends, however it ends.
"""

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# Held by every run of the pipeline until its results are stored: not while it downloads company
# profiles, its last phase. Runs share it. A check on demand cannot start while one holds it.
PIPELINE_LOCK = "pipeline.lock"
# Held by a check on demand, so that there is one at a time.
CHECK_LOCK = "check.lock"


class LockHeldError(Exception):
    """Somebody else has the lock."""


@contextmanager
def file_lock(path: Path, *, shared: bool = False, wait: bool = True) -> Iterator[None]:
    """Hold a lock while the block runs.

    Args:
        path: The file that stands for the lock; it is created if it is missing.
        shared: Whether others may hold it at the same time if they share it too.
        wait: Whether to wait until it is free.

    Raises:
        LockHeldError: If it is not free and `wait` is off.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | (0 if wait else fcntl.LOCK_NB)
    with path.open("w") as file:
        try:
            fcntl.flock(file, mode)
        except BlockingIOError as error:
            raise LockHeldError(str(path)) from error
        yield
