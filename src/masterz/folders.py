"""Where things are: the Serato library the app reads and the folders it uses (`reports/folders.json`, git-ignored).

Nothing here is a path of the owner's machine, except the usual Downloads folder and SoulseekQt's, which is only
offered when the user turns Soulseek on (off by default: most Serato users don't use it).
The Serato library is not guessed at start-up: the start page scans the usual places and the user connects one,
or points at the folder (and can change it later in the settings). The add folder has no default either.
Backups stay in `master.BACKUP_DIR` (shown, not settable: moving them would orphan the undo of tracks already mastered).
"""

import json
import os
import subprocess
from pathlib import Path

from masterz import workdir
from masterz.report import REPORTS_DIR

FOLDERS_FILE = REPORTS_DIR / "folders.json"
KEYS = ("serato", "add", "downloads", "soulseek")
DEFAULT_DOWNLOADS = Path.home() / "Downloads"  # files straight in it
DEFAULT_SOULSEEK = Path.home() / "Music" / "Soulseek Downloads" / "complete"  # SoulseekQt: complete/<user>/<folder>/<file>; offered when turned on


def folders_file() -> Path:
    return workdir.in_session("reports/folders.json", FOLDERS_FILE)


def _load() -> dict:
    try:
        data = json.loads(folders_file().read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _path(key: str) -> Path | None:
    value = _load().get(key)
    return Path(value) if isinstance(value, str) and value else None


def serato_dir() -> Path | None:
    """The connected `_Serato_` folder; None until one is connected."""
    return _path("serato")


def add_folder() -> Path | None:
    """Where added tracks go; None until chosen."""
    return _path("add")


def downloads() -> Path:
    return _path("downloads") or DEFAULT_DOWNLOADS


def soulseek() -> Path | None:
    """Soulseek's downloads, once the user turned Soulseek on (by choosing its folder); None when off."""
    return _path("soulseek")


def is_default(key: str) -> bool:
    return _path(key) is None


def save(**changes: str | Path | None) -> None:
    """Change some folders; None forgets one (downloads goes back to its default, Soulseek turns off). Written aside, then swapped."""
    unknown = set(changes) - set(KEYS)
    if unknown:
        raise KeyError(f"unknown folder setting: {', '.join(sorted(unknown))}")
    data = _load()
    for key, value in changes.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = str(value)
    f = folders_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, f)


def tilde(p: Path | str) -> str:
    """`/Users/me/Music` as `~/Music`, for showing."""
    p = Path(p)
    try:
        return "~/" + str(p.relative_to(Path.home())) if p != Path.home() else "~"
    except ValueError:
        return str(p)


def pick_folder(prompt: str, start: Path | None = None) -> Path | None:
    """A folder chosen in the Mac's own dialog (a browser can't give a real path); None if cancelled."""
    where = start if start and start.is_dir() else Path.home()
    script = [
        "activate",
        f'return POSIX path of (choose folder with prompt "{prompt.replace(chr(34), "")}" default location (POSIX file "{where}"))',
    ]
    r = subprocess.run(["osascript", *[x for line in script for x in ("-e", line)]], capture_output=True, text=True)
    if r.returncode != 0:  # cancelled
        return None
    out = r.stdout.strip()
    return Path(out) if out else None
