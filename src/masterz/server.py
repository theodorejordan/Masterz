"""Local web server for the app: JSON API under /api, the built frontend (web/dist) everywhere else.

One background job at a time (analyse, master or undo): processing a track uses about 1 GB, and the Mac has 8 GB.
Only 127.0.0.1 is listened on: nothing is reachable from the network.
"""

import json
import threading
import uuid
from dataclasses import asdict, replace
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from masterz import master as mastering
from masterz import serato, tags
from masterz.classify import Rules, classify
from masterz.measure import Measurement
from masterz.report import PROJECT_DIR, REPORTS_DIR, cache_key, load_cache, measure_all

SETTINGS_FILE = REPORTS_DIR / "settings.json"
WEB_DIST = PROJECT_DIR / "web" / "dist"
EDITABLE = ("target_lufs", "turn_down", "limit_budget_db")

app = FastAPI(title="Masterz")


# Settings

def load_rules() -> Rules:
    try:
        saved = json.loads(SETTINGS_FILE.read_text())
        return replace(Rules(), **{k: v for k, v in saved.items() if k in EDITABLE})
    except (OSError, ValueError, TypeError):
        return Rules()


class SettingsIn(BaseModel):
    target_lufs: float
    turn_down: bool
    limit_budget_db: float


@app.put("/api/settings")
def put_settings(s: SettingsIn) -> dict:
    if not -16 <= s.target_lufs <= -6 or not 0 <= s.limit_budget_db <= 6:
        raise HTTPException(400, "target between -16 and -6 LUFS, limiting budget between 0 and 6 dB")
    REPORTS_DIR.mkdir(exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s.model_dump()))
    return asdict(load_rules())


# Jobs

class Job:
    def __init__(self, kind: str, paths: list[Path]):
        self.id = uuid.uuid4().hex[:8]
        self.kind = kind
        self.paths = paths
        self.done = 0
        self.current: str | None = None
        self.results: list[dict] = []  # {path, ok, message}
        self.running = True

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "total": len(self.paths), "done": self.done,
                "current": self.current, "results": self.results, "running": self.running}


job: Job | None = None
job_lock = threading.Lock()


def start(kind: str, paths: list[Path], work) -> dict:
    global job
    with job_lock:
        if job and job.running:
            raise HTTPException(409, "another job is running")
        job = Job(kind, paths)
    current = job

    def run():
        try:
            work(current)
        except Exception as e:  # a crash must end the job, not leave it "running" forever
            current.results.append({"path": None, "ok": False, "message": str(e)})
        finally:
            current.current = None
            current.running = False

    threading.Thread(target=run, daemon=True).start()
    return current.to_dict()


@app.get("/api/job")
def get_job() -> dict | None:
    return job.to_dict() if job else None


# Crates and tracks

@app.get("/api/state")
def get_state() -> dict:
    return {"serato_running": mastering.serato_running(), "settings": asdict(load_rules()),
            "backup_dir": str(mastering.BACKUP_DIR)}


@app.get("/api/crates")
def get_crates() -> list[dict]:
    return [{"name": c.name, "parts": c.parts, "count": len(serato.crate_tracks(c))} for c in serato.list_crates()]


def track_row(path: Path, cache: dict, rules: Rules) -> dict:
    row = {"path": str(path), "name": path.stem, "format": path.suffix.lower().lstrip("."), "exists": path.exists(),
           "measured": False, "masterz": None, "has_backup": False}
    if not row["exists"]:
        return row
    row["masterz"] = tags.read_masterz(path)
    row["has_backup"] = mastering.backup_path(path).exists()
    cached = cache.get(cache_key(path))
    if cached:
        m = Measurement(**{k: v for k, v in cached.items() if k in Measurement.__dataclass_fields__})
        v = classify(m, rules)
        row |= {"measured": True, "quality": m.quality, "bitrate_kbps": m.bitrate_kbps, "lufs": m.lufs,
                "true_peak": m.true_peak, "plr": round(m.plr, 1), "cutoff_khz": m.cutoff_khz,
                "verdict": v.verdict, "gain_db": v.gain_db, "flags": v.flags, "redownload": v.redownload}
    return row


@app.get("/api/tracks")
def get_tracks(crate: str) -> list[dict]:
    paths = serato.tracks_under(crate)
    cache, rules = load_cache(), load_rules()
    return [track_row(p, cache, rules) for p in paths]


class PathsIn(BaseModel):
    paths: list[str]


@app.post("/api/analyse")
def analyse(body: PathsIn) -> dict:
    paths = [Path(p) for p in body.paths if Path(p).exists()]

    def work(j: Job):
        def progress(done, total, path):
            j.done, j.current = done, path.stem
        _, errors = measure_all(paths, progress)
        j.results = [{"path": None, "ok": False, "message": e} for e in errors]
        j.done = len(paths)

    return start("analyse", paths, work)


@app.post("/api/master")
def master(body: PathsIn) -> dict:
    if mastering.serato_running():
        raise HTTPException(409, "Serato is open: close it first")
    paths = [Path(p) for p in body.paths]
    rules = load_rules()

    def work(j: Job):
        for path in paths:
            j.current = path.stem
            try:
                measured, errors = measure_all([path])
                if errors:
                    raise RuntimeError(errors[0])
                m = measured[0]
                r = mastering.master_track(path, m, classify(m, rules), rules)
                measure_all([path])  # cache the new file's measurement
                j.results.append({"path": str(path), "ok": True,
                                  "message": f"{r.lufs_before:.1f} → {r.lufs_after:.1f} LUFS"})
            except Exception as e:  # nothing was written for this track
                j.results.append({"path": str(path), "ok": False, "message": str(e)})
            j.done += 1

    return start("master", paths, work)


@app.post("/api/undo")
def undo(body: PathsIn) -> dict:
    if mastering.serato_running():
        raise HTTPException(409, "Serato is open: close it first")
    paths = [Path(p) for p in body.paths]

    def work(j: Job):
        for path in paths:
            j.current = path.stem
            try:
                mastering.undo(path)
                measure_all([path])
                j.results.append({"path": str(path), "ok": True, "message": "original restored"})
            except Exception as e:
                j.results.append({"path": str(path), "ok": False, "message": str(e)})
            j.done += 1

    return start("undo", paths, work)


# Frontend

if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/{rest:path}", include_in_schema=False)
def index(rest: str):
    page = WEB_DIST / "index.html"
    if not page.exists():
        raise HTTPException(404, "frontend not built: cd web && npm install && npm run build")
    return FileResponse(page, headers={"Cache-Control": "no-cache"})
