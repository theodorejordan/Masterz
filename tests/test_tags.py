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
