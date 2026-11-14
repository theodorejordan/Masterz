from fastapi.testclient import TestClient

from masterz import master, report, server, serato
from tests.test_serato import make_library


def test_crates_and_tracks(tmp_path, monkeypatch):
    lib = make_library(tmp_path, {"2027": ["a.mp3"], "2027%%main": ["b.mp3"]})
    monkeypatch.setattr(serato, "SERATO_DIR", lib)
    monkeypatch.setattr(serato.list_crates, "__defaults__", (lib,))
    monkeypatch.setattr(serato.crate_tracks, "__defaults__", (lib,))
    monkeypatch.setattr(serato.tracks_under, "__defaults__", (lib,))
    monkeypatch.setattr(report, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(master, "serato_running", lambda: False)
    client = TestClient(server.app)

    assert [c["parts"] for c in client.get("/api/crates").json()] == [["2027"], ["2027", "main"]]
    tracks = client.get("/api/tracks", params={"crate": "2027"}).json()
    assert [t["name"] for t in tracks] == ["a", "b"]  # the parent crate shows its subcrates' tracks
    assert not tracks[0]["exists"]
    assert tracks[1]["crates"] == ["2027%%main"]
    assert all(c["modified"] > 0 for c in client.get("/api/crates").json())

    assert client.get("/api/state").json()["settings"]["target_lufs"] == -11
    client.put("/api/settings", json={"target_lufs": -12, "turn_down": False, "limit_budget_db": 2, "punch_floor_db": 11})
    assert client.get("/api/state").json()["settings"]["target_lufs"] == -12
    assert client.put("/api/settings", json={"target_lufs": -30, "turn_down": True, "limit_budget_db": 2, "punch_floor_db": 11}).status_code == 400


def test_audio_only_for_crate_tracks(tmp_path, monkeypatch):
    lib = make_library(tmp_path, {"House": [str(tmp_path / "a.mp3").lstrip("/")]})
    for fn in (serato.list_crates, serato.crate_tracks):
        monkeypatch.setattr(fn, "__defaults__", (lib,))
    (tmp_path / "a.mp3").write_bytes(b"ID3")
    client = TestClient(server.app)
    assert client.get("/api/audio", params={"path": str(tmp_path / "a.mp3")}).status_code == 200
    assert client.get("/api/audio", params={"path": "/etc/passwd"}).status_code == 404
    assert client.get("/api/audio", params={"path": str(tmp_path / "a.mp3"), "source": "before"}).status_code == 404


def test_replace_check_then_apply(tmp_path, monkeypatch):
    import time

    from masterz import replace
    from tests.test_master import music
    from tests.test_replace import new_copy, old_track, other_song

    monkeypatch.setattr(master, "BACKUP_DIR", tmp_path / "backup")
    monkeypatch.setattr(master, "LOG_FILE", tmp_path / "backup" / "log.jsonl")
    monkeypatch.setattr(master, "serato_running", lambda: False)
    monkeypatch.setattr(report, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "settings.json")
    (tmp_path / "lib").mkdir()
    (tmp_path / "new").mkdir()
    old = old_track(tmp_path)
    lib = make_library(tmp_path, {"House": [str(old).lstrip("/")]})
    for fn in (serato.list_crates, serato.crate_tracks, serato.tracks_under):
        monkeypatch.setattr(fn, "__defaults__", (lib,))
    client = TestClient(server.app)

    def check(f):
        return client.post("/api/replace/check", params={"path": str(old)}, content=f.read_bytes(),
                           headers={"X-Filename": f.name}).json()

    refused = check(new_copy(tmp_path, other_song(), name="other.mp3"))
    assert not refused["ok"] and refused["id"] is None
    assert client.post("/api/replace/check", params={"path": "/etc/passwd"}, content=b"x").status_code == 404

    ok = check(new_copy(tmp_path, music()))
    assert ok["ok"] and ok["lossless"] and ok["quality"] == "MP3 320k"
    assert client.post("/api/replace", json={"path": str(old), "id": ok["id"]}).status_code == 200
    while (j := client.get("/api/job").json())["running"]:
        time.sleep(0.2)
    assert j["results"][0]["ok"], j["results"]
    assert "replaced, kept as is" in j["results"][0]["message"]
    assert replace.replaced_path(old).exists()
    assert client.get("/api/tracks", params={"crate": "House"}).json()[0]["replaced"]
    assert not list(replace.incoming_dir().iterdir())
