import json

import pytest
from fastapi.testclient import TestClient

from masterz import folders, server, subtitles
from tests.test_serato import make_library


@pytest.fixture
def client(tmp_path, monkeypatch):
    folders.save(serato=make_library(tmp_path, {"2027": ["a.mp3"], "2027%%main": ["b.mp3"]}))
    monkeypatch.setattr(subtitles, "SUBTITLES_FILE", tmp_path / "reports" / "subtitles.json")
    return TestClient(server.app)


def shown(client):
    return {c["name"]: c["subtitle"] for c in client.get("/api/crates").json()}


def put(client, crate, text):
    return client.put("/api/crates/subtitle", json={"crate": crate, "subtitle": text})


def test_a_subtitle_is_kept_per_crate_then_removed(client):
    assert shown(client) == {"2027": "", "2027%%main": ""}
    assert put(client, "2027%%main", "  Été,\n 2 h du matin ").json() == {"subtitle": "Été, 2 h du matin"}
    assert shown(client) == {"2027": "", "2027%%main": "Été, 2 h du matin"}
    put(client, "2027%%main", " ")
    assert json.loads(subtitles.SUBTITLES_FILE.read_text()) == {}


def test_a_long_subtitle_is_cut_and_an_unknown_crate_refused(client):
    assert len(put(client, "2027", "x" * 500).json()["subtitle"]) == subtitles.MAX_LENGTH
    assert put(client, "nope", "x").status_code == 404


def test_an_unreadable_file_is_never_overwritten(client):
    subtitles.SUBTITLES_FILE.parent.mkdir()
    subtitles.SUBTITLES_FILE.write_text("{broken")
    assert shown(client) == {"2027": "", "2027%%main": ""}  # the crates still show
    assert put(client, "2027", "x").status_code == 500
    assert subtitles.SUBTITLES_FILE.read_text() == "{broken"
