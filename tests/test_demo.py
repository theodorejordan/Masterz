"""The hosted demo: each visitor works on their own copy, the originals never change, the visitor's disk is out of reach."""

import json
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
