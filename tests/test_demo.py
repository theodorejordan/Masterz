"""The hosted demo: each visitor works on their own copy, the originals never change, the visitor's disk is out of reach."""

import json
from pathlib import Path
import time

from fastapi.testclient import TestClient

from masterz import demo, server
from tests.test_master import ffmpeg_write, music


def library(tmp_path):
    """A demo library of one quiet WAV, built the way `masterz demo build` does."""
    source = tmp_path / "source"
    source.mkdir()
    ffmpeg_write(music(seconds=20), source / "quiet.wav", "-c:a", "pcm_s16le")
    plan = tmp_path / "tracks.json"
    plan.write_text(json.dumps([{"file": "quiet.wav", "artist": "Somebody", "title": "Quiet One", "kind": "wav",
                                 "crates": ["House", "House%%Deep"], "licence": "CC BY 4.0"}]))
    out = tmp_path / "library"
    demo.build(source, plan, out)
    return out


def visitor(sessions):
    return TestClient(demo.Middleware(server.app, sessions))


def test_two_visitors_never_see_each_others_changes(tmp_path):
    lib = library(tmp_path)
    original = lib / "tracks" / "Somebody - Quiet One.wav"
    before = original.read_bytes()
    sessions = demo.Sessions(tmp_path / "sessions", lib)
    a, b = visitor(sessions), visitor(sessions)

    state = a.get("/api/state").json()
    assert state["serato_dir"] and not state["serato_running"]
    b.get("/api/state")
    assert a.cookies.get(demo.COOKIE) and b.cookies.get(demo.COOKIE) and a.cookies.get(demo.COOKIE) != b.cookies.get(demo.COOKIE)
    assert [c["name"] for c in a.get("/api/crates").json()] == ["House", "House%%Deep"]
    track_a = a.get("/api/tracks", params={"crate": "House"}).json()[0]
    track_b = b.get("/api/tracks", params={"crate": "House"}).json()[0]
    assert track_a["path"] != track_b["path"]
    assert track_a["measured"] and track_a["verdict"] == "bring-up"  # measured at build time: opens at once
    assert a.get("/api/analysis").json()["measured"] == 1

    assert a.post("/api/master", json={"paths": [track_a["path"]]}).status_code == 200
    while (j := a.get("/api/job").json())["running"]:
        time.sleep(0.2)
    assert j["results"][-1]["ok"], j["results"]
    assert a.get("/api/tracks", params={"crate": "House"}).json()[0]["masterz"]
    assert b.get("/api/job").json() is None  # jobs are per visitor
    assert not b.get("/api/tracks", params={"crate": "House"}).json()[0]["masterz"]
    assert original.read_bytes() == before  # the shared original is untouched
    assert a.get("/api/audio", params={"path": track_a["path"], "source": "before"}).status_code == 200
    assert b.get("/api/audio", params={"path": track_a["path"]}).status_code == 404  # not one of b's tracks

    a.put("/api/settings", json={"target_lufs": -9, "turn_down": False, "limit_budget_db": 3, "punch_floor_db": 11})
    assert a.get("/api/state").json()["settings"]["target_lufs"] == -9
    assert b.get("/api/state").json()["settings"]["target_lufs"] == -11


def test_the_visitors_disk_is_out_of_reach(tmp_path):
    sessions = demo.Sessions(tmp_path / "sessions", library(tmp_path))
    client = visitor(sessions)
    assert client.post("/api/folders/scan").status_code == 403
    assert client.post("/api/folders/pick", params={"kind": "serato"}).status_code == 403
    assert client.put("/api/folders", json={"serato": "/"}).status_code == 403
    assert client.post("/api/add/check", params={"crate": "House"}, content=b"x").status_code == 403
    assert client.post("/api/replace/check", params={"path": "/etc/passwd"}, content=b"x").status_code == 403


def test_an_expired_session_comes_back_fresh_under_the_same_id(tmp_path):
    sessions = demo.Sessions(tmp_path / "sessions", library(tmp_path))
    client = visitor(sessions)
    path = client.get("/api/tracks", params={"crate": "House"}).json()[0]["path"]
    sid = client.cookies.get(demo.COOKIE)
    sessions.seen[sid] = 0  # idle for ages
    sessions.sweep()
    assert not sessions.folder(sid).exists()
    assert client.get("/api/tracks", params={"crate": "House"}).json()[0]["path"] == path  # the open page still works


def test_a_session_links_the_originals_and_undo_still_works(tmp_path):
    """Symlinks, not hard links: on Fly.io's overlayfs a hard link first copies the whole file (a minute's wait for
    the first visitor after each wake-up). Mastering swaps the link for a real file; Undo puts the original back."""
    lib = library(tmp_path)
    original = lib / "tracks" / "Somebody - Quiet One.wav"
    before = original.read_bytes()
    sessions = demo.Sessions(tmp_path / "sessions", lib)
    client = visitor(sessions)
    path = client.get("/api/tracks", params={"crate": "House"}).json()[0]["path"]
    track = Path(path)
    assert track.is_symlink() and track.resolve() == original.resolve()

    def run(kind):
        assert client.post(f"/api/{kind}", json={"paths": [path]}).status_code == 200
        while (j := client.get("/api/job").json())["running"]:
            time.sleep(0.2)
        assert j["results"][-1]["ok"], j["results"]

    run("master")
    assert not track.is_symlink() and track.read_bytes() != before  # the visitor's own file now
    assert original.read_bytes() == before
    run("undo")
    assert track.read_bytes() == before
    assert original.read_bytes() == before
    sessions.seen[client.cookies.get(demo.COOKIE)] = 0
    sessions.sweep()  # deleting the session removes the links, never what they point to
    assert original.read_bytes() == before


def test_a_track_not_mastered_yet_shows_the_waveform_made_at_build_time(tmp_path, monkeypatch):
    """No decoding on the click (5.7 s for a WAV on the demo's machine); a mastered track's is made from its file."""
    lib = library(tmp_path)
    built = json.loads((lib / "waveforms" / "Somebody - Quiet One.wav.json").read_text())
    sessions = demo.Sessions(tmp_path / "sessions", lib)
    monkeypatch.setattr(server, "sessions", sessions)
    decoded = []
    real = server.measure_waveform
    monkeypatch.setattr(server, "measure_waveform", lambda f: decoded.append(f) or real(f))
    client = visitor(sessions)
    path = client.get("/api/tracks", params={"crate": "House"}).json()[0]["path"]
    assert client.get("/api/waveform", params={"path": path}).json() == built
    assert decoded == []
    assert client.post("/api/master", json={"paths": [path]}).status_code == 200
    while (j := client.get("/api/job").json())["running"]:
        time.sleep(0.2)
    assert j["results"][-1]["ok"], j["results"]
    after = client.get("/api/waveform", params={"path": path}).json()
    assert decoded == [Path(path)] and after["duration"] == built["duration"] and after["low"] != built["low"]
