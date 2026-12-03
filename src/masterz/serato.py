"""Read Serato's library: crates and the tracks they hold. Read-only.

Serato files are a flat list of tags: 4-byte ASCII name, 4-byte big-endian length, payload.
Tags starting with "o" (e.g. "otrk") hold nested tags; strings ("p...", "t...", "vrsn") are UTF-16 big-endian.
A crate is `_Serato_/Subcrates/<name>.crate`, where "%%" separates parent and child crates.
Track paths are stored relative to the root of the drive holding the `_Serato_` folder.
"""

from dataclasses import dataclass
from pathlib import Path

from masterz import folders

SERATO_FOLDER = "_Serato_"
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


def current_dir(serato_dir: Path | None = None) -> Path | None:
    """The folder asked for, else the connected library (None while none is)."""
    return serato_dir or folders.serato_dir()


def list_crates(serato_dir: Path | None = None) -> list[Crate]:
    serato_dir = current_dir(serato_dir)
    if serato_dir is None:
        return []
    files = sorted((serato_dir / "Subcrates").glob("*.crate"), key=lambda f: [p.lower() for p in f.stem.split(CRATE_SEPARATOR)])
    return [Crate(f.stem, f) for f in files]


def drive_root(serato_dir: Path) -> Path:
    """`~/Music/_Serato_` → `/`; `/Volumes/USB/_Serato_` → `/Volumes/USB`."""
    parts = serato_dir.resolve().parts
    if len(parts) >= 3 and parts[1] == "Volumes":
        return Path(*parts[:3])
    return Path("/")


def crate_tracks(crate: Crate, serato_dir: Path | None = None) -> list[Path]:
    serato_dir = current_dir(serato_dir)
    if serato_dir is None:
        return []
    root = drive_root(serato_dir)
    paths = []
    for name, payload in parse_tags(crate.file.read_bytes()):
        if name != "otrk":
            continue
        for sub, value in parse_tags(payload):
            if sub == "ptrk":
                paths.append(root / utf16(value))
    return paths


def tracks_under(prefix: str, serato_dir: Path | None = None) -> list[Path]:
    """Tracks of a crate and all its subcrates, without duplicates, in crate order."""
    serato_dir = current_dir(serato_dir)
    seen: dict[Path, None] = {}
    for crate in list_crates(serato_dir):
        if crate.name == prefix or crate.name.startswith(prefix + CRATE_SEPARATOR):
            for path in crate_tracks(crate, serato_dir):
                seen.setdefault(path)
    return list(seen)


# Finding a library (read-only): where Serato keeps it, and what a folder holds

@dataclass(frozen=True)
class Library:
    path: Path  # the `_Serato_` folder
    where: str  # "Music folder", or the external drive's name
    crates: int
    tracks: int  # different tracks over all crates

    @property
    def empty(self) -> bool:
        return self.crates == 0


def inspect(path: Path, where: str = "") -> Library:
    """What a `_Serato_` folder holds."""
    crates = list_crates(path)
    tracks = {p for c in crates for p in crate_tracks(c, path)}
    return Library(path, where or path.parent.name, len(crates), len(tracks))


def places(home: Path | None = None, volumes: Path = Path("/Volumes")) -> list[tuple[Path, str]]:
    """Where Serato keeps its folder: in the Music folder of the main drive, and at the root of every external drive
    it imported music from (https://support.serato.com/hc/en-us/articles/204022904). (folder, where)."""
    found = [((home or Path.home()) / "Music" / SERATO_FOLDER, "Music folder")]
    try:
        for volume in sorted(volumes.iterdir()):
            if volume.resolve() != Path("/"):  # the startup disk shows up here too, as a link to "/"
                found.append((volume / SERATO_FOLDER, volume.name))
    except OSError:
        pass
    return found


def scan(home: Path | None = None, volumes: Path = Path("/Volumes")) -> tuple[list[Library], list[Path]]:
    """(the libraries found, the places looked in). A folder, not a walk of the disk: it is always in one of them."""
    spots = places(home, volumes)
    libraries = []
    for folder, where in spots:
        try:
            if folder.is_dir():
                libraries.append(inspect(folder, where))
        except OSError:
            continue
    return libraries, [f for f, _ in spots]


def resolve_folder(chosen: Path) -> Path:
    """The `_Serato_` folder for a folder the user picked: itself, or the one inside it (a Music folder, a drive)."""
    if chosen.name == SERATO_FOLDER and chosen.is_dir():
        return chosen
    if (chosen / SERATO_FOLDER).is_dir():
        return chosen / SERATO_FOLDER
    raise ValueError(f"No {SERATO_FOLDER} folder in {chosen}")
