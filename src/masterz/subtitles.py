"""Crate subtitles: the owner's own words under a crate's title. Serato has none, so Masterz stores them
(`reports/subtitles.json`, git-ignored) and nothing is written to Serato.

Keyed by the crate's full name ("2027%%main"), the only thing that identifies a crate. A crate renamed in Serato loses its
subtitle on screen; the text stays in the file and comes back with the old name.
"""

import json
import os
import threading
from pathlib import Path

from masterz import workdir
from masterz.report import REPORTS_DIR

SUBTITLES_FILE = REPORTS_DIR / "subtitles.json"
MAX_LENGTH = 200
_lock = threading.Lock()  # two saves at once (FastAPI's threads) must not lose one


def subtitles_file() -> Path:
    return workdir.in_session("reports/subtitles.json", SUBTITLES_FILE)


def load() -> dict[str, str]:
    try:
        return json.loads(subtitles_file().read_text())
    except FileNotFoundError:
        return {}


def save(crate: str, text: str) -> str:
    """Keep a crate's subtitle, on one line; an empty one is removed. Returns what was kept."""
    text = " ".join(text.split())[:MAX_LENGTH].rstrip()
    with _lock:
        all_ = load()  # an unreadable file raises: never overwritten with a single subtitle
        if text:
            all_[crate] = text
        else:
            all_.pop(crate, None)
        f = subtitles_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(all_, indent=1, ensure_ascii=False))
        os.replace(tmp, f)
    return text
