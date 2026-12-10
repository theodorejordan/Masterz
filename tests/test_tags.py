import pytest
from mutagen.id3 import COMM, GEOB, ID3, TXXX

from masterz import tags

AUTOTAGS = b"\x01\x01124.00\x006.500\x000.000\x00"


def make_mp3(path, version):
    t = ID3()
    t.add(COMM(encoding=0, lang="XXX", desc="", text=["odd language code"]))  # mutagen rewrites this one
    t.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Autotags", data=AUTOTAGS))
    t.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=bytes(range(256))))
    t.add(TXXX(encoding=1, desc="SERATO_PLAYCOUNT", text=["23"]))
    t.save(path, v2_version=version)
    with open(path, "ab") as f:
        f.write(b"\xff\xfb" + bytes(5000))  # stands for the audio frames


def test_only_masterz_and_autogain_change(tmp_path):
    for version in (3, 4):
        f = tmp_path / f"v{version}.mp3"
        make_mp3(f, version)
        before = tags.frames_snapshot(f)
        audio = f.read_bytes()[-5002:]
        tags.mark_mastered(f, {"lufs_after": -9.0}, 3.25)
        after = tags.frames_snapshot(f)
        assert {k for k in before if before[k] != after.get(k)} == {"GEOB:Serato Autotags"}
        assert tags.read_masterz(f) == {"lufs_after": -9.0}
        assert f.read_bytes()[-5002:] == audio
        auto = ID3(f)["GEOB:Serato Autotags"].data
        assert auto == b"\x01\x01124.00\x003.250\x000.000\x00"
        assert ID3(f)["TXXX:SERATO_PLAYCOUNT"].text == ["23"]  # mutagen still reads the file


def test_tag_keeps_its_size_when_it_fits(tmp_path):
    f = tmp_path / "a.mp3"
    make_mp3(f, 4)
    size = len(f.read_bytes())
    tags.mark_mastered(f, {"x": 1}, 0.0)
    assert len(f.read_bytes()) == size  # mutagen leaves padding, the MASTERZ frame fits in it


def test_reading_the_tag_from_the_file_skips_the_audio_and_finds_the_same_tag(tmp_path):
    """read_tag_file reads only the tag (the demo's cold disk: 19 s to open a crate when whole files were read)."""
    from tests.test_master import make

    for kind in ("mp3-gapless", "wav16", "aiff"):
        folder = tmp_path / kind
        folder.mkdir()
        f = make(folder, kind)
        tags.mark_mastered(f, {"lufs_after": -9.0}, 1.5)
        assert tags.read_tag_file(f) == tags.read_tag(f.read_bytes()), kind
        assert tags.read_masterz(f) == {"lufs_after": -9.0}, kind
    v3 = tmp_path / "v3.mp3"
    make_mp3(v3, 3)
    assert tags.read_tag_file(v3) == tags.read_tag(v3.read_bytes())
    for name, data in (("none.mp3", b"\xff\xfb" + bytes(100)), ("no-id3.wav", b"RIFF" + bytes(40))):
        (tmp_path / name).write_bytes(data)
        assert tags.read_tag_file(tmp_path / name) is None, name
    cut = tmp_path / "cut.mp3"
    cut.write_bytes(b"ID3")  # a cut-off header: an error, as with read_tag, so read_masterz says "not mastered"
    with pytest.raises(IndexError):
        tags.read_tag_file(cut)
    assert tags.read_masterz(cut) is None
