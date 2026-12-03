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


def test_nothing_connected_means_no_crates(tmp_path):
    assert serato.list_crates() == []
    assert serato.tracks_under("2027") == []


def test_connected_library_is_the_default(tmp_path):
    from masterz import folders

    lib = make_library(tmp_path, {"2027": ["a.mp3"], "2027%%main": ["b.mp3"]})
    folders.save(serato=lib)
    assert [c.name for c in serato.list_crates()] == ["2027", "2027%%main"]
    assert serato.tracks_under("2027") == [Path("/a.mp3"), Path("/b.mp3")]


def test_inspect_counts_crates_and_different_tracks(tmp_path):
    lib = make_library(tmp_path, {"2027": ["a.mp3", "b.mp3"], "2027%%main": ["b.mp3", "c.mp3"]})
    found = serato.inspect(lib)
    assert (found.crates, found.tracks, found.empty) == (2, 3, False)
    assert serato.inspect(make_library(tmp_path / "other", {})).empty


def test_scan_looks_in_the_music_folder_and_on_external_drives(tmp_path):
    home, volumes = tmp_path / "home", tmp_path / "Volumes"
    music = home / "Music" / "_Serato_" / "Subcrates"
    music.mkdir(parents=True)
    (music / "House.crate").write_bytes(crate_bytes("a.mp3"))
    usb = volumes / "USB" / "_Serato_" / "Subcrates"
    usb.mkdir(parents=True)  # a library with no crate
    (volumes / "Empty drive").mkdir()  # no _Serato_ at all

    libraries, looked = serato.scan(home, volumes)
    assert [(lib.where, lib.crates, lib.empty) for lib in libraries] == [("Music folder", 1, False), ("USB", 0, True)]
    assert home / "Music" / "_Serato_" in looked and volumes / "Empty drive" / "_Serato_" in looked
    assert serato.scan(tmp_path / "nobody", tmp_path / "no volumes")[0] == []  # nothing there: no crash


def test_a_chosen_folder_is_resolved_to_the_serato_folder(tmp_path):
    lib = make_library(tmp_path, {"House": []})
    assert serato.resolve_folder(lib) == lib  # the folder itself
    assert serato.resolve_folder(tmp_path) == lib  # the folder holding it (Music, a drive)
    import pytest

    with pytest.raises(ValueError, match="No _Serato_ folder"):
        serato.resolve_folder(tmp_path / "elsewhere")
