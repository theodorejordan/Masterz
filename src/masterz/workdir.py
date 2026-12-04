"""Where Masterz keeps its own files: settings, measurement cache, folder settings (`reports/`) and backups.

Normally fixed (the constants of each module). In the hosted demo, each visitor has a session folder and these files
live inside it, so visitors never see or change each other's files (docs/DECISIONS.md > Showcase).

The session is a context variable (https://docs.python.org/3/library/contextvars.html): the demo's middleware sets it
for each request; it follows the request into FastAPI's thread pool by itself, into job threads through
`contextvars.copy_context()`, and into worker processes through `call_in`.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_session: ContextVar[Path | None] = ContextVar("masterz_session", default=None)


def session() -> Path | None:
    """The demo visitor's folder; None in the normal app."""
    return _session.get()


@contextmanager
def use(folder: Path | None):
    token = _session.set(folder)
    try:
        yield
    finally:
        _session.reset(token)


def in_session(name: str, normal: Path) -> Path:
    """`normal` in the app; `<session>/<name>` in a demo session."""
    s = session()
    return s / name if s is not None else normal


def call_in(folder: Path | None, fn, *args):
    """Run `fn(*args)` in a session: for a process pool, where context variables don't follow."""
    with use(folder):
        return fn(*args)
