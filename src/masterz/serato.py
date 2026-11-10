"""Read Serato's library: crates and the tracks they hold. Read-only.

Serato files are a flat list of tags: 4-byte ASCII name, 4-byte big-endian length, payload.
Tags starting with "o" (e.g. "otrk") hold nested tags; strings ("p...", "t...", "vrsn") are UTF-16 big-endian.
A crate is `_Serato_/Subcrates/<name>.crate`, where "%%" separates parent and child crates.
Track paths are stored relative to the root of the drive holding the `_Serato_` folder.
"""

from dataclasses import dataclass
from pathlib import Path

SERATO_DIR = Path.home() / "Music" / "_Serato_"
CRATE_SEPARATOR = "%%"


def parse_tags(data: bytes) -> list[tuple[str, bytes]]:
    tags = []
    i = 0
    while i + 8 <= len(data):
        name = data[i : i + 4].decode("ascii", "replace")
        length = int.from_bytes(data[i + 4 : i + 8], "big")
        tags.append((name, data[i + 8 : i + 8 + length]))
        i += 8 + length
    return tags


def utf16(payload: bytes) -> str:
    return payload.decode("utf-16-be").rstrip("\x00")


@dataclass(frozen=True)
class Crate:
    name: str  # full name with "%%", e.g. "2027%%all%%main"
    file: Path

    @property
    def parts(self) -> list[str]:
        return self.name.split(CRATE_SEPARATOR)

    @property
    def display(self) -> str:
        return " / ".join(self.parts)


def list_crates(serato_dir: Path = SERATO_DIR) -> list[Crate]:
    files = sorted((serato_dir / "Subcrates").glob("*.crate"), key=lambda f: [p.lower() for p in f.stem.split(CRATE_SEPARATOR)])
    return [Crate(f.stem, f) for f in files]


def drive_root(serato_dir: Path) -> Path:
    """`~/Music/_Serato_` → `/`; `/Volumes/USB/_Serato_` → `/Volumes/USB`."""
    parts = serato_dir.resolve().parts
    if len(parts) >= 3 and parts[1] == "Volumes":
        return Path(*parts[:3])
    return Path("/")


def crate_tracks(crate: Crate, serato_dir: Path = SERATO_DIR) -> list[Path]:
    root = drive_root(serato_dir)
    paths = []
    for name, payload in parse_tags(crate.file.read_bytes()):
        if name != "otrk":
            continue
        for sub, value in parse_tags(payload):
            if sub == "ptrk":
                paths.append(root / utf16(value))
    return paths


def tracks_under(prefix: str, serato_dir: Path = SERATO_DIR) -> list[Path]:
    """Tracks of a crate and all its subcrates, without duplicates, in crate order."""
    seen: dict[Path, None] = {}
    for crate in list_crates(serato_dir):
        if crate.name == prefix or crate.name.startswith(prefix + CRATE_SEPARATOR):
            for path in crate_tracks(crate, serato_dir):
                seen.setdefault(path)
    return list(seen)
