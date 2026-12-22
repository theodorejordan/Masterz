from pathlib import Path

import numpy as np
import pytest
from mutagen.id3 import ID3, TALB, TIT2, TPE1

from masterz import add, folders, master, report, serato, tags
from masterz.classify import Rules, is_stale
from masterz.measure import measure
from tests.test_master import make, music
from tests.test_serato import make_library


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Backups, pending list and cache in tmp_path; Serato closed."""
    monkeypatch.setattr(master, "BACKUP_DIR", tmp_path / "backup")
    monkeypatch.setattr(master, "LOG_FILE", tmp_path / "backup" / "log.jsonl")
    (tmp_path / "backup").mkdir()
    monkeypatch.setattr(add, "PENDING_FILE", tmp_path / "pending.json")
    monkeypatch.setattr(report, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(master, "LEFT_ALONE_FILE", tmp_path / "left_alone.json")
    monkeypatch.setattr(master, "serato_running", lambda: False)
    return tmp_path


def test_split_name():
    assert add.split_name("Inland Knights - Hard bread") == ("Inland Knights", "Hard bread")
    assert add.split_name("A - B - C (Edit)") == ("A", "B - C (Edit)")
    assert add.split_name("untitled") == ("", "untitled")


def test_clean_names():
    assert add.clean_names("Sub Basics", "Sub Basics - Corners") == ("Sub Basics", "Corners")
    assert add.clean_names("Mr G.", "Mmmm (Original Mix) [Free Download]") == ("Mr G.", "Mmmm (Original Mix)")
    assert add.clean_names("A", "A1. Track (320)") == ("A", "Track")
    assert add.clean_names("808 State", "Pacific 202") == ("808 State", "Pacific 202")
    assert add.file_name("AC/DC", "Live: Here") == "AC-DC - Live Here"


def test_plan(tmp_path):
    f = make(tmp_path, "mp3-no-header")  # no tag: from the file name
    assert add.plan(f, "01 - Morose - Holy Ghost.mp3", "aiff", tmp_path)[0] == tmp_path / "Morose - Holy Ghost.mp3"
    with pytest.raises(add.AddError):
        add.plan(f, "cover.jpg", "mp3", tmp_path)
    ID3().save(f)
    id3 = ID3(f)
    id3.add(TIT2(encoding=3, text="Sub Basics - Corners"))
    id3.add(TPE1(encoding=3, text="Sub Basics"))
    id3.save(f, v2_version=3)
    assert add.plan(f, "x.mp3", "mp3", tmp_path)[0] == tmp_path / "Sub Basics - Corners.mp3"
    # Renaming off (Settings > Adding tracks): the file keeps the name it came with
    assert add.plan(f, "01 - weird name.mp3", "mp3", tmp_path, rename=False)[0] == tmp_path / "01 - weird name.mp3"


def test_target_suffix():
    assert add.target_suffix(".flac", "flac", "mp3") == ".mp3"
    assert add.target_suffix(".flac", "flac", "aiff") == ".aiff"
    assert add.target_suffix(".aif", "pcm_s16be", "aiff") == ".aif"
    assert add.target_suffix(".wav", "pcm_s24le", "mp3") == ".mp3"
    assert add.target_suffix(".m4a", "aac", "aiff") == ".mp3"  # lossy: always MP3
    assert add.target_suffix(".mp3", "mp3", "wav") == ".mp3"


def test_caps_keeps_other_frames(tmp_path):
    f = make(tmp_path, "mp3-gapless")
    id3 = ID3()
    id3.add(TIT2(encoding=3, text="Ipanema Jazz (Sean McCabe Basement mix)"))
    id3.add(TPE1(encoding=3, text="MDA Grooves"))
    id3.add(TALB(encoding=3, text="Universo Positivo Remixed"))
    id3.save(f, v2_version=3)
    audio_before = f.read_bytes()[len(f.read_bytes()) - 50000 :]
    album_before = tags.frames_snapshot(f)["TALB"]

    assert add.caps(f) == ("MDA GROOVES", "IPANEMA JAZZ (SEAN MCCABE BASEMENT MIX)")
    id3 = ID3(f)
    assert str(id3["TIT2"]) == "IPANEMA JAZZ (SEAN MCCABE BASEMENT MIX)"
    assert str(id3["TPE1"]) == "MDA GROOVES"
    assert tags.frames_snapshot(f)["TALB"] == album_before  # album untouched, byte for byte
    assert f.read_bytes().endswith(audio_before)


def test_caps_from_file_name_without_tag(tmp_path):
    f = make(tmp_path, "mp3-no-header")
    named = f.rename(tmp_path / "Isaac Carter - Bad Girl.mp3")
    assert add.caps(named) == ("ISAAC CARTER", "BAD GIRL")
    assert str(ID3(named)["TIT2"]) == "BAD GIRL"


def test_append_to_crate(sandbox):
    lib = make_library(sandbox, {"2027%%new house": ["Users/me/a.mp3"]})
    crate = serato.list_crates(lib)[0]
    before = crate.file.read_bytes()
    track = Path("/Users/me/Ébène - Café.mp3")

    assert add.append_to_crate("2027%%new house", track, lib)
    assert serato.crate_tracks(crate, lib) == [Path("/Users/me/a.mp3"), track]
    assert crate.file.read_bytes().startswith(before)  # nothing changed, one entry appended
    assert len(list((sandbox / "backup" / "Crates").iterdir())) == 1
    assert not add.append_to_crate("2027%%new house", track, lib)  # already there: left as is


def test_append_refused_while_serato_open(sandbox, monkeypatch):
    lib = make_library(sandbox, {"House": []})
    monkeypatch.setattr(master, "serato_running", lambda: True)
    with pytest.raises(add.AddError):
        add.append_to_crate("House", Path("/a.mp3"), lib)


def test_pending_waits_for_serato(sandbox, monkeypatch):
    lib = make_library(sandbox, {"House": []})
    track = sandbox / "t.mp3"
    track.write_bytes(b"x")
    add.queue("House", track)
    add.queue("House", track)  # once only
    monkeypatch.setattr(master, "serato_running", lambda: True)
    assert add.apply_pending(lib) == []
    assert add.pending_under("House") == [track]

    monkeypatch.setattr(master, "serato_running", lambda: False)
    assert [i["ok"] for i in add.apply_pending(lib)] == [True]
    assert serato.crate_tracks(serato.list_crates(lib)[0], lib) == [track]
    assert add.load_pending() == []


def test_add_track_leaves_a_quiet_download_to_do(sandbox, monkeypatch):
    monkeypatch.setattr(serato, "list_crates", lambda *a: [])
    downloads = sandbox / "dl"
    downloads.mkdir()
    src = make(downloads, "mp3-gapless", music(level=0.12, noise=0.04))  # quiet: brought up
    named = src.rename(downloads / "Morose - Holy Ghost.mp3")
    folder = sandbox / "new folder 2027"

    c = add.check(named, named.name, folder=folder)
    assert c.ok and c.name == "Morose - Holy Ghost.mp3" and not c.redownload

    added = add.add_track(named, named.name, folder=folder)
    dest = folder / "Morose - Holy Ghost.mp3"
    assert added.path == str(dest) and added.becomes is None and "to master" in added.message
    assert str(ID3(dest)["TPE1"]) == "MOROSE"
    assert not tags.read_masterz(dest)  # not mastered: it's to do, like any track (owner, 2026-12-22)
    assert report.load_cache()  # measured by the check, not again
    assert not add.check(named, named.name, folder=folder).ok  # already there


@pytest.mark.parametrize("fmt,suffix", [("mp3", ".mp3"), ("aiff", ".aiff"), ("wav", ".wav")])
def test_flac_becomes_the_format_chosen(sandbox, monkeypatch, fmt, suffix):
    monkeypatch.setattr(serato, "list_crates", lambda *a: [])
    trash = sandbox / "trash"
    monkeypatch.setattr(add, "_to_trash", lambda p: p.rename(trash))
    from tests.test_master import ffmpeg_write

    src = sandbox / "dl.flac"
    ffmpeg_write(music(20), src, "-c:a", "flac", "-metadata", "title=Bé",
                 "-metadata", "artist=Aa", "-metadata", "album=Keep me")
    folder = sandbox / "out"
    rules = Rules(min_cutoff_khz=0)  # the synthetic track has no real treble: not a fake copy here
    c = add.check(src, src.name, rules, folder=folder, fmt=fmt)
    assert c.ok and c.converted and c.name == f"Aa - Bé{suffix}"
    added = add.add_track(src, src.name, rules, folder=folder, fmt=fmt)
    held = folder / "Aa - Bé.flac"
    assert added.path == str(held) and added.becomes == fmt and measure(held).codec == "flac"
    assert add.read_names(held) == ("AA", "BÉ")  # already in capitals
    dest = folder / f"Aa - Bé{suffix}"
    outcome, message, after, left = add.convert_one(held, measure(held), rules, fmt)
    assert outcome == "done" and "mastered" in message and left is None, message  # quiet: brought up
    assert after["path"] == str(dest) and not held.exists()
    t = tags.read_tag(dest.read_bytes())
    assert add._text(t.get("TIT2")) == "BÉ" and add._text(t.get("TPE1")) == "AA" and add._text(t.get("TALB")) == "Keep me"
    assert tags.read_masterz(dest)
    m = measure(dest)
    assert m.true_peak <= -1.0 and m.lufs > -15
    if fmt == "mp3":
        assert m.codec == "mp3" and m.bitrate_kbps == 320
        assert master.lossless_backup(dest) and not trash.exists()
        assert not master.backup_path(dest).exists()  # one encode: no unmastered MP3 ever existed
        assert "aim" in tags.read_masterz(dest) and not is_stale(tags.read_masterz(dest), rules)  # not "settings changed" at once


def test_trash_download(sandbox, monkeypatch):
    monkeypatch.setattr(folders, "DEFAULT_DOWNLOADS", sandbox / "Downloads")
    monkeypatch.setattr(folders, "DEFAULT_SOULSEEK", sandbox / "Soulseek Downloads" / "complete")
    monkeypatch.setattr(Path, "home", lambda: sandbox)
    (sandbox / "Downloads").mkdir()
    (sandbox / ".Trash").mkdir()
    (sandbox / "Downloads" / "a.wav").write_bytes(b"abc")
    picked = sandbox / "picked"
    picked.write_bytes(b"abd")
    assert add.trash_download("a.wav", picked) == []  # not the same file: left alone
    picked.write_bytes(b"abc")
    assert add.trash_download("a.wav", picked) == [str(sandbox / "Downloads" / "a.wav")]
    assert (sandbox / ".Trash" / "a.wav").exists()

    # Soulseek: complete/<user>/<album>/<file>; the user's folder goes once it holds nothing else
    album = sandbox / "Soulseek Downloads" / "complete" / "sudu" / "Never Too Late"
    album.mkdir(parents=True)
    (album / "x.mp3").write_bytes(b"x1")
    (album / "y.mp3").write_bytes(b"y1")
    (album / ".DS_Store").write_bytes(b"")
    picked.write_bytes(b"x1")
    assert add.trash_download("x.mp3", picked) == []  # Soulseek off (the default): its folder isn't looked in
    folders.save(soulseek=sandbox / "Soulseek Downloads" / "complete")
    assert add.trash_download("x.mp3", picked) == [str(album / "x.mp3")]  # y.mp3 is still there: folders stay
    picked.write_bytes(b"y1")
    assert add.trash_download("y.mp3", picked) == [str(album / "y.mp3"), str(album), str(album.parent)]
    assert (sandbox / "Soulseek Downloads" / "complete").is_dir()  # Soulseek's own folder stays

    # Downloads: an album unzipped in it; the file goes, its folder stays (owner, 2026-12-14)
    unzipped = sandbox / "Downloads" / "Album"
    unzipped.mkdir()
    (unzipped / "01 b.mp3").write_bytes(b"b1")
    picked.write_bytes(b"b1")
    assert add.trash_download("01 b.mp3", picked) == [str(unzipped / "01 b.mp3")]
    assert unzipped.is_dir()
    # the path the dialog gave: taken as it is, but only in Downloads or Soulseek, never from the library
    (unzipped / "02 c.mp3").write_bytes(b"c1")
    elsewhere = sandbox / "Music" / "02 c.mp3"
    elsewhere.parent.mkdir()
    elsewhere.write_bytes(b"c1")
    picked.write_bytes(b"c1")
    assert add.trash_download("02 c.mp3", picked, elsewhere) == [] and elsewhere.exists()
    assert add.trash_download("02 c.mp3", picked, unzipped / "02 c.mp3") == [str(unzipped / "02 c.mp3")]


def test_the_dialog_opens_where_the_last_file_was_picked(sandbox, monkeypatch):
    monkeypatch.setattr(folders, "DEFAULT_DOWNLOADS", sandbox / "Downloads")
    assert add.pick_start() == sandbox / "Downloads"  # the first time
    album = sandbox / "Downloads" / "Album" / "CD1"
    album.mkdir(parents=True)
    add.last_pick_file().parent.mkdir(parents=True, exist_ok=True)
    add.last_pick_file().write_text(str(album))
    assert add.pick_start() == album
    album.rmdir()
    assert add.pick_start() == album.parent  # gone: the nearest folder above it


def test_api_check_then_add_into_crate(sandbox, monkeypatch):
    import time

    from fastapi.testclient import TestClient

    from masterz import replace, server

    lib = make_library(sandbox, {"2027%%new house": []})
    folders.save(serato=lib)
    monkeypatch.setattr(server, "SETTINGS_FILE", sandbox / "settings.json")
    folder = sandbox / "Users" / "new folder 2027"
    folders.save(add=folder)
    monkeypatch.setattr(serato, "drive_root", lambda d: sandbox)  # the test library's "drive"
    src = make(sandbox, "mp3-gapless")
    client = TestClient(server.app)

    r = client.post("/api/add/check", params={"crate": "2027%%new house"}, content=src.read_bytes(),
                    headers={"X-Filename": "Mr%20G%20-%20Mmmm.mp3"}).json()
    assert r["ok"] and r["name"] == "Mr G - Mmmm.mp3" and r["id"]
    assert client.post("/api/add/check", params={"crate": "nope"}, content=b"x").status_code == 404

    client.post("/api/add", json={"crate": "2027%%new house", "items": [{"id": r["id"], "filename": r["filename"]}]})
    while (job := client.get("/api/job").json())["running"]:
        time.sleep(0.2)
    assert all(x["ok"] for x in job["results"]), job["results"]
    dest = folder / "Mr G - Mmmm.mp3"
    assert str(ID3(dest)["TIT2"]) == "MMMM"
    assert serato.crate_tracks(serato.list_crates(lib)[0], lib) == [dest]  # Serato closed: straight into the crate
    assert not list(replace.incoming_dir().glob(f"{r['id']}.*"))


def test_a_flac_added_is_kept_to_redo_and_undo_from(sandbox, monkeypatch):
    """Owner, 2026-12-14: the FLAC an MP3 was made from in one pass is kept; redo and undo make the MP3 again from it,
    one encode, the tag kept (only the Masterz mark and Serato's auto-gain change)."""
    monkeypatch.setattr(serato, "list_crates", lambda *a: [])
    from tests.test_master import ffmpeg_write

    src = sandbox / "dl.flac"
    ffmpeg_write(music(), src, "-c:a", "flac", "-metadata", "title=Bé", "-metadata", "artist=Aa")
    folder = sandbox / "out"
    rules = Rules(min_cutoff_khz=0)
    held = Path(add.add_track(src, src.name, rules, folder=folder).path)
    original = held.read_bytes()
    assert add.convert_one(held, measure(held), rules, "mp3")[0] == "done"
    dest = folder / "Aa - Bé.mp3"
    kept = master.lossless_backup(dest)
    assert kept and kept.name == "Aa - Bé.mp3.flac" and kept.read_bytes() == original
    assert master.has_original(dest) and not master.backup_path(dest).exists()
    title = tags.read_tag(dest.read_bytes()).get("TIT2")
    first = tags.read_masterz(dest)

    louder = Rules(min_cutoff_khz=0, target_lufs=-9.0, punch_floor_db=8.0)
    outcome, result = master.redo_one(dest, louder, serato_knows=False)
    assert outcome == "done", result
    again = tags.read_masterz(dest)
    assert again["aim"] != first["aim"] and not is_stale(again, louder)
    assert result.lufs_after > first["lufs_after"]
    assert tags.read_tag(dest.read_bytes()).get("TIT2").data == title.data  # tag kept
    assert measure(dest).true_peak <= -1.0

    master.undo(dest)
    assert tags.read_masterz(dest) is None
    # not mastered: the FLAC's own loudness (a real track: −14.9 both; this white noise loses its top band in the MP3)
    assert abs(measure(dest).lufs - measure(master.lossless_backup(dest)).lufs) < 0.6
    assert tags.read_tag(dest.read_bytes()).get("TIT2").data == title.data
    assert master.lossless_backup(dest)  # still there


def test_a_track_to_convert_stays_out_of_serato(sandbox):
    """Owner, 2026-12-22: converted after Serato saw it, it would lose its cues (Serato links them to the path)."""
    lib = make_library(sandbox, {"House": []})
    crate = serato.list_crates(lib)[0]
    flac, wav = sandbox / "a.flac", sandbox / "b.wav"
    for f in (flac, wav):
        f.write_bytes(b"x")
        add.queue("House", f, "mp3")
    assert add.apply_pending(lib) == [] and serato.crate_tracks(crate, lib) == []
    assert add.held() == {flac: "mp3", wav: "mp3"} and add.pending_under("House") == [flac, wav]

    assert add.release(wav) and not add.release(wav)  # its format kept: in as it is
    assert [i["ok"] for i in add.apply_pending(lib)] == [True]
    assert serato.crate_tracks(crate, lib) == [wav]

    flac.rename(sandbox / "a.mp3")  # converted, then the app stopped before noting it
    add.apply_pending(lib)
    assert serato.crate_tracks(crate, lib) == [wav, sandbox / "a.mp3"] and add.load_pending() == []


def test_a_bad_file_added_anyway_is_not_converted(sandbox, monkeypatch):
    monkeypatch.setattr(serato, "list_crates", lambda *a: [])
    from tests.test_master import ffmpeg_write

    src = sandbox / "dl.m4a"
    ffmpeg_write(music(10), src, "-c:a", "aac", "-b:a", "96k", "-metadata", "title=B", "-metadata", "artist=A")
    added = add.add_track(src, src.name, folder=sandbox / "out")
    assert added.becomes is None and added.path.endswith("A - B.m4a") and "re-download" in added.message


def test_a_failed_conversion_changes_nothing(sandbox, monkeypatch):
    f = sandbox / "a.flac"
    f.write_bytes(b"not audio")
    m = measure(make(sandbox, "wav16", music(5)))
    assert add.convert_one(f, m, Rules(), "mp3")[0] == "failed"
    assert f.exists() and not (sandbox / "a.mp3").exists()


def test_api_add_a_flac_then_master_or_keep_it(sandbox, monkeypatch):
    import time
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient

    from masterz import server
    from tests.test_master import ffmpeg_write

    # Threads, not processes: a new process wouldn't see the sandbox, and would write to the real backup folder
    monkeypatch.setattr(server, "ProcessPoolExecutor", ThreadPoolExecutor)

    lib = make_library(sandbox, {"House": []})
    folders.save(serato=lib, add=sandbox / "Users" / "new")
    monkeypatch.setattr(server, "SETTINGS_FILE", sandbox / "settings.json")
    monkeypatch.setattr(serato, "drive_root", lambda d: sandbox)
    client = TestClient(server.app)

    def wait():
        while (job := client.get("/api/job").json())["running"]:
            time.sleep(0.1)
        assert all(x["ok"] for x in job["results"]), job["results"]

    def add_flac(name):
        src = sandbox / "dl.flac"
        x = music(10)
        x += np.random.default_rng(1).normal(0, 0.01, x.shape).astype("float32")
        ffmpeg_write(x, src, "-c:a", "flac", "-af", "lowpass=20000:p=2,lowpass=20000:p=2,lowpass=20000:p=2,lowpass=20000:p=2")
        r = client.post("/api/add/check", params={"crate": "House"}, content=src.read_bytes(),
                        headers={"X-Filename": f"A%20-%20{name}.flac"}).json()
        assert r["ok"] and not r["redownload"], r
        client.post("/api/add", json={"crate": "House", "items": [{"id": r["id"], "filename": r["filename"]}]})
        wait()

    crate = serato.list_crates(lib)[0]
    add_flac("One")
    add_flac("Two")
    rows = client.get("/api/tracks", params={"crate": "House"}).json()
    assert [(r["name"], r["format"], r["becomes"], r["measured"]) for r in rows] == [
        ("A - One", "flac", "mp3", True), ("A - Two", "flac", "mp3", True)]
    assert serato.crate_tracks(crate, lib) == []

    assert client.post("/api/add/keep", json={"paths": [rows[1]["path"]]}).status_code == 200
    assert client.post("/api/add/keep", json={"paths": [rows[1]["path"]]}).status_code == 404
    assert [p.name for p in serato.crate_tracks(crate, lib)] == ["A - Two.flac"]

    client.post("/api/master", json={"paths": [rows[0]["path"]], "crate": "House"})
    wait()
    assert [p.name for p in serato.crate_tracks(crate, lib)] == ["A - Two.flac", "A - One.mp3"]
    rows = {r["name"]: r for r in client.get("/api/tracks", params={"crate": "House"}).json()}
    assert rows["A - One"]["masterz"] and rows["A - One"]["has_backup"] and rows["A - One"]["becomes"] is None
