"""Local web server for the app: JSON API under /api, the built frontend (web/dist) everywhere else.

One background job at a time (master, undo or replace): processing a track uses about 1 GB, and the Mac has 8 GB.
Analysis is a separate shared queue (analysis.py), paused while a job runs.
Only 127.0.0.1 is listened on: nothing is reachable from the network.
"""

import json
import threading
from concurrent.futures import ProcessPoolExecutor, as_completed
import uuid
from dataclasses import asdict, replace
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from masterz import master as mastering
from masterz import replace as replacing
from masterz import serato, tags
from masterz.analysis import Analysis
from masterz.classify import Rules, classify
from masterz.measure import Measurement
from masterz.report import PROJECT_DIR, REPORTS_DIR, cache_key, load_cache, measure_all, remember

SETTINGS_FILE = REPORTS_DIR / "settings.json"
WEB_DIST = PROJECT_DIR / "web" / "dist"
MASTER_WORKERS = 2  # tracks mastered at once: about 1 GB each, the Mac has 8 GB
EDITABLE = ("target_lufs", "turn_down", "limit_budget_db", "punch_floor_db")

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
    punch_floor_db: float


@app.put("/api/settings")
def put_settings(s: SettingsIn) -> dict:
    if not -16 <= s.target_lufs <= -6 or not 0 <= s.limit_budget_db <= 8 or not 6 <= s.punch_floor_db <= 16:
        raise HTTPException(400, "target -16 to -6 LUFS, limiting 0 to 8 dB, punch floor 6 to 16 dB")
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
    # modified: when Serato last wrote the crate file (adding or removing tracks; it sometimes rewrites several at once)
    return [{"name": c.name, "parts": c.parts, "count": len(serato.crate_tracks(c)), "modified": c.file.stat().st_mtime}
            for c in serato.list_crates()]


def crates_by_track() -> dict[Path, list[str]]:
    """Every crate each track is in (195 small files: a few ms)."""
    found: dict[Path, list[str]] = {}
    for c in serato.list_crates():
        for p in serato.crate_tracks(c):
            found.setdefault(p, []).append(c.name)
    return found


def track_row(path: Path, cache: dict, rules: Rules, left_alone: dict, crates: dict | None = None) -> dict:
    row = {"path": str(path), "name": path.stem, "format": path.suffix.lower().lstrip("."), "exists": path.exists(),
           "crates": (crates or {}).get(path, []),
           "measured": False, "masterz": None, "has_backup": False, "replaced": False, "left_alone": None}
    if not row["exists"]:
        return row
    row["masterz"] = tags.read_masterz(path)
    row["left_alone"] = mastering.left_alone_reason(path, rules, left_alone)
    row["has_backup"] = mastering.backup_path(path).exists()
    row["replaced"] = replacing.replaced_path(path).exists()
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
    cache, rules, left_alone = load_cache(), load_rules(), mastering._load_left_alone()
    crates = crates_by_track()
    return [track_row(p, cache, rules, left_alone, crates) for p in paths]


class PathsIn(BaseModel):
    paths: list[str]


class AnalyseIn(PathsIn):
    crate: str


# Analysis: one shared queue (see analysis.py); paused while a job runs

analysis = Analysis(paused=lambda: bool(job and job.running))


def unmeasured() -> list[Path]:
    """Every track of every crate not measured yet (2,219 tracks: under 0.1 s)."""
    cache = load_cache()
    return sorted(p for p in crate_track_set() if p.exists() and cache_key(p) not in cache)


@app.get("/api/analysis")
def get_analysis() -> dict:
    """The queue, and each crate's share of it: [done, total] for the crates opened (a parent counts its subcrates'
    tracks too), or every crate once "analyse all" was asked; the tracks being measured, the failures, and how many
    tracks of the crates are neither measured nor asked for ("analyse all" shows while there are some)."""
    snap = analysis.snapshot()
    crates: dict[str, list[int]] = {}
    if snap["wanted"]:
        by_track = crates_by_track()
        for p in snap["wanted"]:
            names = {"%%".join(c.split("%%")[: i + 1]) for c in by_track.get(p, []) for i in range(c.count("%%") + 1)}
            if "library" not in snap["scopes"]:
                names &= snap["scopes"]  # a track opened with one crate doesn't make the others it's in show
            for name in names:
                entry = crates.setdefault(name, [0, 0])
                entry[1] += 1
                entry[0] += p in snap["finished"]
    done = len(snap["finished"])
    return {
        "running": snap["running"],
        "run": snap["run"],
        "done": done,
        "total": len(snap["wanted"]),
        "crates": crates,
        "current": sorted(str(p) for p in snap["current"]),
        "errors": snap["errors"],
        "unqueued": len([p for p in unmeasured() if p not in snap["wanted"]]),
    }


@app.post("/api/analyse")
def analyse(body: AnalyseIn) -> dict:
    """Add a crate's tracks to the queue (those already measured or asked for are skipped)."""
    cache = load_cache()
    analysis.add([p for p in map(Path, body.paths) if p.exists() and cache_key(p) not in cache], body.crate)
    return get_analysis()


@app.post("/api/analyse/library")
def analyse_library() -> dict:
    """Every track not measured yet: once done, crates open without waiting."""
    analysis.add(unmeasured(), "library")
    return get_analysis()


@app.post("/api/master")
def master(body: PathsIn) -> dict:
    if mastering.serato_running():
        raise HTTPException(409, "Serato is open: close it first")
    paths = [Path(p) for p in body.paths]
    rules = load_rules()

    def work(j: Job):
        measured, errors = measure_all(paths)
        j.results += [{"path": None, "ok": False, "message": e} for e in errors]
        j.current = f"{len(measured)} tracks, {MASTER_WORKERS} at a time"
        with ProcessPoolExecutor(MASTER_WORKERS) as pool:
            futures = {pool.submit(mastering.master_one, Path(m.path), m, classify(m, rules), rules): m for m in measured}
            for future in as_completed(futures):
                m = futures[future]
                path = Path(m.path)
                outcome, value = future.result()
                if outcome == "done":
                    remember(path, value.after)
                    message = f"{value.lufs_before:.1f} → {value.lufs_after:.1f} LUFS"
                elif outcome == "left-alone":
                    mastering.record_left_alone(path, value, rules)
                    message = f"left as is: {value}"
                else:
                    message = value
                j.results.append({"path": str(path), "ok": outcome != "failed", "message": message})
                j.done += 1
                j.current = path.stem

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
                message = replacing.undo_step(path)
                measure_all([path])
                j.results.append({"path": str(path), "ok": True, "message": message})
            except Exception as e:
                j.results.append({"path": str(path), "ok": False, "message": str(e)})
            j.done += 1

    return start("undo", paths, work)


# Replace a track by a better copy (dropped in the app): check first, nothing written; then replace and master

def crate_track(path: str) -> Path:
    p = Path(path)
    if p not in crate_track_set():
        raise HTTPException(404, "not a track of a Serato crate")
    if not p.exists():
        raise HTTPException(404, "no such file")
    return p


INCOMING_MAX_AGE_S = 24 * 3600


@app.post("/api/replace/check")
async def replace_check(path: str, request: Request) -> dict:
    """The dropped file's bytes as the body, its name in `X-Filename` (for the extension)."""
    import time

    old = crate_track(path)
    incoming = replacing.incoming_dir()
    incoming.mkdir(parents=True, exist_ok=True)
    for f in incoming.iterdir():  # dropped files never applied
        if time.time() - f.stat().st_mtime > INCOMING_MAX_AGE_S:
            f.unlink(missing_ok=True)
    suffix = Path(request.headers.get("x-filename", "new.mp3")).suffix.lower()[:6]
    drop_id = uuid.uuid4().hex[:12]
    new = incoming / f"{drop_id}{suffix}"
    new.write_bytes(await request.body())

    def run() -> dict:
        measured, errors = measure_all([old])
        if not measured:
            return asdict(replacing.Check(False, f"the old track can't be measured: {errors}"))
        return asdict(replacing.check(old, new, measured[0], load_rules()))

    result = await run_in_threadpool(run)
    if not result["ok"]:
        new.unlink(missing_ok=True)
    return result | {"id": drop_id if result["ok"] else None}


class ReplaceIn(BaseModel):
    path: str
    id: str


@app.post("/api/replace")
def replace_apply(body: ReplaceIn) -> dict:
    if mastering.serato_running():
        raise HTTPException(409, "Serato is open: close it first")
    path = crate_track(body.path)
    found = [f for f in replacing.incoming_dir().glob(f"{body.id}.*") if body.id.isalnum()]
    if not found:
        raise HTTPException(404, "the dropped file is gone: drop it again")
    new = found[0]
    rules = load_rules()

    def work(j: Job):
        j.current = path.stem
        measured, errors = measure_all([path])
        if not measured:
            raise mastering.MasterzError(f"the old track can't be measured: {errors}")
        try:
            r = replacing.replace_track(path, new, measured[0], rules)
        except Exception as e:  # nothing was written
            j.results.append({"path": str(path), "ok": False, "message": f"not replaced: {e}"})
            j.done = 1
            return
        new.unlink(missing_ok=True)
        remember(path, r.after)
        how = "kept as is" if r.lossless else f"lined up ({r.lag_ms:+.1f} ms, re-encoded)"
        m = Measurement(**{k: v for k, v in r.after.items() if k in Measurement.__dataclass_fields__})
        v = classify(m, rules)
        if v.redownload:
            message = f"replaced, {how}; not mastered: the new copy is on the re-download list too"
        elif not v.touched:
            message = f"replaced, {how}; {m.lufs:.1f} LUFS, nothing more to do"
        else:
            outcome, value = mastering.master_one(path, m, v, rules)
            if outcome == "done":
                remember(path, value.after)
                message = f"replaced, {how}; mastered {value.lufs_before:.1f} → {value.lufs_after:.1f} LUFS"
            elif outcome == "left-alone":
                mastering.record_left_alone(path, value, rules)
                message = f"replaced, {how}; left as is: {value}"
            else:
                message = f"replaced, {how}; mastering failed: {value}"
        j.results.append({"path": str(path), "ok": True, "message": message})
        j.done = 1

    return start("replace", [path], work)


# Listening: waveform and audio of a track (the current file, or the original from the backup)

EXCERPT_S = 45
WAVE_BUCKETS = 4000  # enough detail to zoom in (about 15 per second on a 4-minute track)
WAVE_RATE = 8000
_wave_cache: dict[str, dict] = {}


def crate_track_set() -> set[Path]:
    return {p for c in serato.list_crates() for p in serato.crate_tracks(c)}


def audio_file(path: str, source: str) -> Path:
    """Only tracks of Serato crates, or their backup: the server never hands out other files."""
    p = Path(path)
    if p not in crate_track_set():
        raise HTTPException(404, "not a track of a Serato crate")
    f = mastering.backup_path(p) if source == "before" else p
    if not f.exists():
        raise HTTPException(404, "no such file" if source != "before" else "no backup for this track")
    return f


def waveform(f: Path) -> dict:
    """Peaks (min, max) per bucket on a mono 8 kHz decode, and the start of the busiest 45 s after the intro."""
    import subprocess

    import numpy as np

    key = cache_key(f)
    if key in _wave_cache:
        return _wave_cache[key]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-map", "0:a:0", "-ac", "1", "-ar", str(WAVE_RATE),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)
    duration = len(x) / WAVE_RATE
    n = len(x) // WAVE_BUCKETS * WAVE_BUCKETS
    buckets = x[:n].reshape(WAVE_BUCKETS, -1)
    rms = np.sqrt((buckets.astype(np.float64) ** 2).mean(axis=1))
    width = max(1, round(EXCERPT_S / duration * WAVE_BUCKETS)) if duration else 1
    energy = np.convolve(rms, np.ones(width), mode="valid")  # loudness of each 45 s window
    first = int(WAVE_BUCKETS * 0.2)  # skip the DJ intro
    best = first + int(np.argmax(energy[first:])) if len(energy) > first else 0
    out = {"duration": round(duration, 2), "min": np.round(buckets.min(axis=1), 3).tolist(),
           "max": np.round(buckets.max(axis=1), 3).tolist(),
           "suggested_start": round(max(0.0, min(best / WAVE_BUCKETS * duration, duration - EXCERPT_S)), 1),
           "excerpt": EXCERPT_S}
    _wave_cache[key] = out
    return out


@app.get("/api/waveform")
def get_waveform(path: str, source: str = "current") -> dict:
    return waveform(audio_file(path, source))


@app.get("/api/audio")
def get_audio(path: str, source: str = "current"):
    f = audio_file(path, source)
    types = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".aif": "audio/aiff", ".aiff": "audio/aiff",
             ".flac": "audio/flac", ".m4a": "audio/mp4", ".mp4": "audio/mp4"}
    return FileResponse(f, media_type=types.get(f.suffix.lower(), "application/octet-stream"))


# Frontend

if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/{rest:path}", include_in_schema=False)
def index(rest: str):
    page = WEB_DIST / "index.html"
    if not page.exists():
        raise HTTPException(404, "frontend not built: cd web && npm install && npm run build")
    return FileResponse(page, headers={"Cache-Control": "no-cache"})
