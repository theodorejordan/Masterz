from pathlib import Path

from masterz import serato


def tag(name: str, payload: bytes) -> bytes:
    return name.encode("ascii") + len(payload).to_bytes(4, "big") + payload


def text(s: str) -> bytes:
    return s.encode("utf-16-be")


def crate_bytes(*paths: str) -> bytes:
    header = tag("vrsn", text("1.0/Serato ScratchLive Crate")) + tag("ovct", tag("tvcn", text("song")))
    return header + b"".join(tag("otrk", tag("ptrk", text(p))) for p in paths)


def make_library(tmp_path: Path, crates: dict[str, list[str]]) -> Path:
    serato_dir = tmp_path / "_Serato_"
    (serato_dir / "Subcrates").mkdir(parents=True)
    for name, paths in crates.items():
        (serato_dir / "Subcrates" / f"{name}.crate").write_bytes(crate_bytes(*paths))
    return serato_dir


def test_crate_tracks_are_absolute_paths(tmp_path):
    lib = make_library(tmp_path, {"House": ["Users/me/Music/a.mp3", "Users/me/Music/é b.mp3"]})
    crate = serato.list_crates(lib)[0]
    assert serato.crate_tracks(crate, lib) == [Path("/Users/me/Music/a.mp3"), Path("/Users/me/Music/é b.mp3")]


def test_subcrates_sort_under_their_parent(tmp_path):
    lib = make_library(tmp_path, {"2027": [], "2027 reste": [], "2027%%all": [], "2027%%all%%main": []})
    assert [c.name for c in serato.list_crates(lib)] == ["2027", "2027%%all", "2027%%all%%main", "2027 reste"]


def test_tracks_under_includes_subcrates_once(tmp_path):
    lib = make_library(tmp_path, {
        "2027": ["a.mp3"], "2027%%main": ["b.mp3", "a.mp3"], "2027 reste": ["c.mp3"],
    })
    assert serato.tracks_under("2027", lib) == [Path("/a.mp3"), Path("/b.mp3")]


def test_drive_root():
    assert serato.drive_root(Path("/Volumes/USB/_Serato_")) == Path("/Volumes/USB")
