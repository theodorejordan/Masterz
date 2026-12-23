from fastapi.testclient import TestClient

from masterz import folders, master, report, server, serato
from tests.test_serato import make_library


def test_crates_and_tracks(tmp_path, monkeypatch):
    lib = make_library(tmp_path, {"2027": ["a.mp3"], "2027%%main": ["b.mp3"]})
    folders.save(serato=lib)
    monkeypatch.setattr(report, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(master, "serato_running", lambda: False)
    client = TestClient(server.app)

    assert [c["parts"] for c in client.get("/api/crates").json()] == [["2027"], ["2027", "main"]]
    tracks = client.get("/api/tracks", params={"crate": "2027"}).json()
    assert [t["name"] for t in tracks] == ["a", "b"]  # the parent crate shows its subcrates' tracks
    assert [t["position"] for t in tracks] == [1, 2]  # numbered across the subcrates, in crate order
    assert not tracks[0]["exists"]
    assert tracks[1]["crates"] == ["2027%%main"]
    assert all(c["modified"] > 0 for c in client.get("/api/crates").json())

    assert client.get("/api/state").json()["settings"]["target_lufs"] == -11
    assert client.get("/api/state").json()["serato_dir"] == str(lib)
    folders.save(serato=None)
    assert client.get("/api/state").json()["serato_dir"] is None
    assert client.get("/api/crates").json() == []  # nothing connected: nothing to show
    folders.save(serato=lib)
    client.put("/api/settings", json={"target_lufs": -12, "turn_down": False, "limit_budget_db": 2, "punch_floor_db": 11})
    assert client.get("/api/state").json()["settings"]["target_lufs"] == -12
    assert client.put("/api/settings", json={"target_lufs": -30, "turn_down": True, "limit_budget_db": 2, "punch_floor_db": 11}).status_code == 400


def test_audio_only_for_crate_tracks(tmp_path, monkeypatch):
    lib = make_library(tmp_path, {"House": [str(tmp_path / "a.mp3").lstrip("/")]})
    folders.save(serato=lib)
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
    folders.save(serato=lib)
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


def test_analysis_reports_the_library_size_and_how_much_is_measured(tmp_path, monkeypatch):
    a, b = tmp_path / "a.mp3", tmp_path / "b.mp3"
    a.write_bytes(b"x")
    b.write_bytes(b"y")
    lib = make_library(tmp_path, {"House": [str(a).lstrip("/"), str(b).lstrip("/"), "gone/missing.mp3"]})
    folders.save(serato=lib)
    monkeypatch.setattr(report, "CACHE_FILE", tmp_path / "cache.json")
    client = TestClient(server.app)

    first = client.get("/api/analysis").json()
    assert (first["library"], first["measured"]) == (2, 0)  # the missing file isn't counted

    report.save_measurements({report.cache_key(a): {"lufs": -12.0}})
    second = client.get("/api/analysis").json()
    assert (second["library"], second["measured"]) == (2, 1)


def test_folders_scan_connect_and_change(tmp_path, monkeypatch):
    lib = make_library(tmp_path, {"House": ["a.mp3"], "House%%deep": ["b.mp3"]})
    empty = make_library(tmp_path / "usb", {})
    monkeypatch.setattr(serato, "scan", lambda: ([serato.inspect(lib, "Music folder"), serato.inspect(empty, "USB")], [lib]))
    client = TestClient(server.app)

    assert client.get("/api/state").json()["serato_dir"] is None
    found = client.post("/api/folders/scan").json()["libraries"]
    assert [(f["where"], f["crates"], f["tracks"], f["empty"]) for f in found] == [("Music folder", 2, 2, False), ("USB", 0, 0, True)]

    # an empty library can't be connected, nor a folder with no _Serato_ in it
    assert client.put("/api/folders", json={"serato": str(empty)}).status_code == 400
    assert client.put("/api/folders", json={"serato": str(tmp_path / "elsewhere")}).status_code == 400
    assert client.get("/api/state").json()["serato_dir"] is None

    # connecting by the folder that holds it works as well
    got = client.put("/api/folders", json={"serato": str(tmp_path)}).json()
    assert got["serato"]["crates"] == 2 and client.get("/api/state").json()["serato_dir"] == str(lib)
    assert [c["name"] for c in client.get("/api/crates").json()] == ["House", "House%%deep"]

    # the other folders: checked, reset by null; unknown keys refused; downloads has a default
    assert got["add"] is None and got["downloads"]["default"] and got["backup"]["path"]
    new_add = tmp_path / "add here"
    assert client.put("/api/folders", json={"add": str(new_add)}).status_code == 400  # not a folder
    new_add.mkdir()
    assert client.put("/api/folders", json={"add": str(new_add), "downloads": str(new_add)}).json()["add"]["path"] == str(new_add)
    after = client.put("/api/folders", json={"downloads": None}).json()
    assert after["downloads"]["default"] and after["add"]["path"] == str(new_add)
    # Soulseek: off until its folder is chosen; its usual folder is offered
    assert after["soulseek"] is None and after["soulseek_usual"]["path"].endswith("no-soulseek")
    assert client.put("/api/folders", json={"soulseek": str(new_add)}).json()["soulseek"]["path"] == str(new_add)
    assert client.put("/api/folders", json={"soulseek": None}).json()["soulseek"] is None
    assert client.put("/api/folders", json={"nope": "x"}).status_code == 400
    assert client.put("/api/folders", json={"add": 3}).status_code == 400

    # disconnecting brings back the start page's state
    assert client.put("/api/folders", json={"serato": None}).json()["serato"] is None
    assert client.get("/api/state").json()["serato_dir"] is None


def test_the_add_folder_must_be_on_the_librarys_drive(tmp_path, monkeypatch):
    lib = make_library(tmp_path, {"House": ["a.mp3"]})
    other_drive = tmp_path / "Volumes" / "USB" / "adds"
    other_drive.mkdir(parents=True)
    monkeypatch.setattr(serato, "drive_root", lambda d: tmp_path / "Volumes" / "OTHER")
    client = TestClient(server.app)
    assert client.put("/api/folders", json={"serato": str(lib)}).status_code == 200
    r = client.put("/api/folders", json={"add": str(other_drive)})
    assert r.status_code == 400 and "same drive" in r.json()["detail"]
    assert folders.add_folder() is None


def test_a_job_says_which_tracks_are_worked_on():
    """The app shows "mastering" on those rows; in a pool, only the first `workers` running futures count."""
    from concurrent.futures import Future

    def future(state: str) -> Future:
        f = Future()
        if state != "pending":
            f.set_running_or_notify_cancel()
        if state == "done":
            f.set_result(None)
        return f

    job = server.Job("master", [])
    states = ["done", "running", "running", "running", "pending"]  # the pool marks one more running than it works on
    job.pool = [(future(s), f"/t/{i}.mp3") for i, s in enumerate(states)]
    assert job.working_on() == ["/t/1.mp3", "/t/2.mp3"][: job.workers]
    job.pool, job.active = [], {"/t/9.mp3"}  # undo, replace: one track at a time
    assert job.to_dict()["active"] == ["/t/9.mp3"]
    job.running = False
    assert job.to_dict()["active"] == []


def test_quality_settings_are_saved_kept_and_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "settings.json")
    client = TestClient(server.app)
    base = {"target_lufs": -11, "turn_down": True, "limit_budget_db": 4.5, "punch_floor_db": 11}
    got = client.get("/api/state").json()
    assert (got["settings"]["min_bitrate_kbps"], got["settings"]["target_format"]) == (224, "mp3")
    assert got["defaults"]["target_lufs"] == -11

    saved = client.put("/api/settings", json=base | {"min_bitrate_kbps": 10000, "target_format": "wav"}).json()
    assert (saved["min_bitrate_kbps"], saved["target_format"]) == (10000, "wav")
    # the mastering values saved alone (they don't send the quality ones) leave the quality settings as they are
    kept = client.put("/api/settings", json=base | {"target_lufs": -10}).json()
    assert (kept["target_lufs"], kept["min_bitrate_kbps"], kept["target_format"]) == (-10, 10000, "wav")
    assert client.put("/api/settings", json=base | {"min_bitrate_kbps": 200}).status_code == 400
    assert client.put("/api/settings", json=base | {"target_format": "flac"}).status_code == 400
    # naming of added files: on by default, saved, kept by other saves, format checked
    assert (kept["rename_added"], kept["rename_format"]) == (True, "artist-title")
    off = client.put("/api/settings", json=base | {"rename_added": False}).json()
    assert off["rename_added"] is False
    assert client.put("/api/settings", json=base).json()["rename_added"] is False
    assert client.put("/api/settings", json=base | {"rename_format": "title-artist"}).status_code == 400
    # tracks mastered at once: 2 by default, 1 to 4, kept by other saves
    assert off["parallel_tracks"] == 2
    assert client.put("/api/settings", json=base | {"parallel_tracks": 3}).json()["parallel_tracks"] == 3
    assert client.put("/api/settings", json=base).json()["parallel_tracks"] == 3
    assert client.put("/api/settings", json=base | {"parallel_tracks": 9}).status_code == 400


def test_a_track_mastered_with_other_settings_is_stale(tmp_path, monkeypatch):
    from masterz.classify import Rules, classify
    from masterz.measure import measure
    from tests.test_master import make

    monkeypatch.setattr(master, "BACKUP_DIR", tmp_path / "backup")
    monkeypatch.setattr(master, "LOG_FILE", tmp_path / "backup" / "log.jsonl")
    monkeypatch.setattr(master, "serato_running", lambda: False)
    f = make(tmp_path, "wav16")
    m = measure(f)
    master.master_track(f, m, classify(m))

    assert server.track_row(f, {}, Rules(), {})["stale"] is False
    row = server.track_row(f, {}, Rules(target_lufs=-9.0, punch_floor_db=6.0), {})
    assert row["stale"] is True and row["has_backup"]  # Master can make it again from the original


def test_serato_opened_stops_the_job_and_closed_reads_the_library_again(tmp_path, monkeypatch):
    from concurrent.futures import Future
    from tests.test_master import make
    from tests.test_report import retag

    track = make(tmp_path, "mp3-gapless")
    lib = make_library(tmp_path, {"House": [str(track).lstrip("/")]})
    folders.save(serato=lib)
    monkeypatch.setattr(report, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(report, "_ids", {})
    report.measure_all([track])
    client = TestClient(server.app)
    watch = server.SeratoWatch()
    monkeypatch.setattr(server, "serato_watch", watch)

    waiting = Future()  # a track not started yet
    job = server.Job("master", [track])
    job.pool = [(waiting, str(track))]
    monkeypatch.setitem(server.jobs, None, job)
    monkeypatch.setattr(master, "serato_running", lambda: True)
    watch.check()
    assert client.get("/api/state").json()["serato_running"]
    assert job.stopped and waiting.cancelled()

    retag(track)  # Serato rewrites the track's tags when it quits
    measured = []
    monkeypatch.setattr(server, "measure_all", lambda paths, *a: measured.extend(paths))
    monkeypatch.setattr(master, "serato_running", lambda: False)
    watch.check()
    state = client.get("/api/state").json()
    assert not state["serato_running"] and state["serato_reading"] is None
    assert measured == []  # found again by its audio, not measured
    assert report.cache_key(track) in report.load_cache()


def test_jobs_queue_up(monkeypatch):
    """Jobs wait their turn, one at a time (owner, 2026-12-14); a track isn't queued twice; one waiting can be dropped;
    a job that writes tracks waits while Serato is open."""
    import threading
    import time
    from pathlib import Path

    from fastapi import HTTPException

    for name in ("jobs", "queues", "finished"):
        monkeypatch.setattr(server, name, {})
    monkeypatch.setattr(server, "runners", set())
    watch = server.SeratoWatch()
    monkeypatch.setattr(server, "serato_watch", watch)
    monkeypatch.setattr(server, "SERATO_POLL_S", 0.05)
    client = TestClient(server.app)
    gate, order = threading.Event(), []

    def work(name, wait=False):
        def run(j):
            if wait:
                gate.wait(5)
            order.append(name)
        return run

    a = server.start("master", [Path("/a.mp3")], work("a", wait=True), "House")
    b = server.start("add", [Path("/in.mp3")], work("b"), "House")
    c = server.start("undo", [Path("/c.mp3")], work("c"))
    j = client.get("/api/job").json()
    assert j["id"] == a["id"] and j["running"] and j["crate"] == "House"
    assert [q["id"] for q in j["queue"]] == [b["id"], c["id"]]
    try:
        server.not_queued([Path("/a.mp3"), Path("/c.mp3")])
        raise AssertionError("queued twice")
    except HTTPException as e:
        assert e.status_code == 409
    assert server.not_queued([Path("/a.mp3"), Path("/d.mp3")]) == [Path("/d.mp3")]
    assert [q["id"] for q in client.delete(f"/api/job/{c['id']}").json()["queue"]] == [b["id"]]
    gate.set()
    while (j := client.get("/api/job").json())["running"]:
        time.sleep(0.02)
    assert order == ["a", "b"] and j["id"] == b["id"]
    assert [f["id"] for f in j["finished"]] == [a["id"], b["id"]]

    watch.open = True  # Serato open: mastering waits
    d = server.start("master", [Path("/d.mp3")], work("d"))
    time.sleep(0.2)
    j = client.get("/api/job").json()
    assert j["id"] == d["id"] and j["running"] and j["current"] == "waiting for Serato to close" and order == ["a", "b"]
    watch.open = False
    while client.get("/api/job").json()["running"]:
        time.sleep(0.02)
    assert order == ["a", "b", "d"]


def test_a_damaged_file_fails_with_its_name_and_a_plain_reason(tmp_path, monkeypatch):
    import time

    broken = tmp_path / "Broken.mp3"
    broken.write_bytes(b"ID3" + bytes(2000))
    folders.save(serato=make_library(tmp_path, {"House": [str(broken).lstrip("/")]}))
    monkeypatch.setattr(master, "serato_running", lambda: False)
    monkeypatch.setattr(report, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "settings.json")
    client = TestClient(server.app)
    client.post("/api/master", json={"paths": [str(broken)]})
    while (j := client.get("/api/job").json())["running"]:
        time.sleep(0.1)
    assert j["results"] == [{"path": str(broken), "ok": False,
                             "message": "the file can't be read: it may be damaged or incomplete"}]
