"""Exclusive locks on files, given up at a deadline rather than waited on forever."""

from __future__ import annotations

import fcntl
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path

POLL_SECONDS = 0.1


class Held(TimeoutError):
    """Another process still holds the lock at the deadline."""


@contextmanager
def exclusive(path: Path, timeout: float, poll: float = POLL_SECONDS) -> Iterator[None]:
    """Hold `path`'s lock, waiting for it up to `timeout` seconds (0: one try),
    trying again every `poll` seconds. The lock file, and its directory when it
    is missing, are made for their owner only."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    with open(path, "a", opener=partial(os.open, mode=0o600)) as handle:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Held(f"{path} still locked after {timeout:g} s") from None
                time.sleep(poll)
        yield
