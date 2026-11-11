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

    assert client.get("/api/state").json()["settings"]["target_lufs"] == -11
    client.put("/api/settings", json={"target_lufs": -12, "turn_down": False, "limit_budget_db": 2})
    assert client.get("/api/state").json()["settings"]["target_lufs"] == -12
    assert client.put("/api/settings", json={"target_lufs": -30, "turn_down": True, "limit_budget_db": 2}).status_code == 400
