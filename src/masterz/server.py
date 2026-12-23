"""Local web server for the app: JSON API under /api, the built frontend (web/dist) everywhere else.

One background job at a time (master, undo or replace): processing a track uses about 1 GB, and the Mac has 8 GB.
Analysis is a separate shared queue (analysis.py), paused while a job runs.
Only 127.0.0.1 is listened on: nothing is reachable from the network. The hosted demo (`MASTERZ_DEMO=1`, demo.py)
is the exception: one session per visitor, each with its own job and analysis, and one track worked on at a time.
"""

import contextvars
import json
import shutil
import threading
import time
from contextlib import asynccontextmanager
from collections.abc import MutableMapping
from concurrent.futures import Future, ProcessPoolExecutor, as_completed
from multiprocessing import Manager
import uuid
from dataclasses import asdict, replace
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from masterz import add as adding
from masterz import master as mastering
from masterz import replace as replacing
from masterz import demo, folders, serato, subtitles, tags, workdir
from masterz.analysis import Analysis
from masterz.classify import MIN_KBPS_CHOICES, PARALLEL_CHOICES, RENAME_FORMATS, TARGET_FORMATS, Rules, classify, is_stale
from masterz.measure import Measurement
from masterz.measure import waveform as measure_waveform
from masterz.report import (PROJECT_DIR, REPORTS_DIR, backfill_audio_ids, cache_key, heal, load_cache, measure_all,
                            remember)

SETTINGS_FILE = REPORTS_DIR / "settings.json"
WEB_DIST = PROJECT_DIR / "web" / "dist"
DEMO = demo.enabled()
DEMO_WORKERS = 1  # the demo's machine has 2 GB: one track at a time, whatever the setting
EDITABLE = ("target_lufs", "turn_down", "limit_budget_db", "punch_floor_db", "min_bitrate_kbps", "target_format",
            "rename_added", "rename_format", "parallel_tracks")

PENDING_POLL_S = 5  # how often tracks waiting for a crate check whether Serato was closed


def watch_pending() -> None:
    """Tracks added while Serato was open go into their crate as soon as it's closed."""
    while True:
        try:
            adding.apply_pending()
        except Exception:  # never stop watching; a failure is kept in the pending list or reported by the next add
            pass
        time.sleep(PENDING_POLL_S)


SERATO_POLL_S = 1  # how often the app checks whether Serato was opened or closed


class SeratoWatch:
    """Serato open: the app is blocked (it rewrites crates and tags when it quits) and a mastering job stops. Closed
    again: the library is read again before the app comes back (owner, 2026-12-14): crates, and the tracks Serato
    rewrote, found again by their audio (report.heal) or measured again if their audio really changed."""

    def __init__(self):
        self.open = False
        self.reading: dict | None = None  # {"step": "finding"|"measuring", "done", "total"} while reading again

    def check(self) -> None:
        now = mastering.serato_running()
        if now and not self.open:
            self.open = True
            j = jobs.get(None)
            if j and j.running:
                j.stop("Serato was opened")
        elif self.open and not now:
            self.reading = {"step": "finding", "done": 0, "total": 0}  # before open turns off: no gap in between
            self.open = False
            self.read_again()

    def read_again(self) -> None:
        try:
            cache = load_cache()
            known = {k.rsplit("|", 2)[0] for k in cache}  # measured before: never-measured tracks wait for their crate
            changed = [p for p in crate_track_set() if str(p) in known and p.exists() and cache_key(p) not in cache]

            def found(done, total):
                self.reading = {"step": "finding", "done": done, "total": total}

            left = heal(changed, found)
            if left:
                def measured(done, total, _path):
                    self.reading = {"step": "measuring", "done": done, "total": total}
                measured(0, len(left), None)
                measure_all(left, measured)
        finally:
            self.reading = None

    def watch(self) -> None:
        while True:
            try:
                self.check()
            except Exception:  # never stop watching
                self.reading = None
            time.sleep(SERATO_POLL_S)


serato_watch = SeratoWatch()
sessions = demo.Sessions() if DEMO else None
demo_slot = threading.Lock()  # the demo's machine works on one visitor's job at a time; the others wait their turn


@asynccontextmanager
async def lifespan(_app):
    if sessions:
        sessions.sweep()
        threading.Thread(target=sessions.sweep_forever, daemon=True).start()
    else:  # tracks waiting for a crate: not in the demo (no adding there)
        threading.Thread(target=watch_pending, daemon=True).start()
        threading.Thread(target=serato_watch.watch, daemon=True).start()
        threading.Thread(target=backfill_audio_ids, daemon=True).start()  # measurements from before audio ids
    yield


app = FastAPI(title="Masterz", lifespan=lifespan)
if sessions:
    app.add_middleware(demo.Middleware, sessions=sessions)


# Settings

def settings_file() -> Path:
    return workdir.in_session("reports/settings.json", SETTINGS_FILE)


def load_rules() -> Rules:
    try:
        saved = json.loads(settings_file().read_text())
        return replace(Rules(), **{k: v for k, v in saved.items() if k in EDITABLE})
    except (OSError, ValueError, TypeError):
        return Rules()


class SettingsIn(BaseModel):
    target_lufs: float
    turn_down: bool
    limit_budget_db: float
    punch_floor_db: float
    min_bitrate_kbps: int | None = None  # the quality settings: None keeps the saved one
    target_format: str | None = None
    parallel_tracks: int | None = None  # tracks mastered at once
    rename_added: bool | None = None  # naming of added files: None keeps the saved one
    rename_format: str | None = None


@app.put("/api/settings")
def put_settings(s: SettingsIn) -> dict:
    if not -16 <= s.target_lufs <= -6 or not 0 <= s.limit_budget_db <= 8 or not 6 <= s.punch_floor_db <= 16:
        raise HTTPException(400, "target -16 to -6 LUFS, limiting 0 to 8 dB, punch floor 6 to 16 dB")
    if s.min_bitrate_kbps is not None and s.min_bitrate_kbps not in MIN_KBPS_CHOICES:
        raise HTTPException(400, f"minimum quality: one of {', '.join(map(str, MIN_KBPS_CHOICES))}")
    if s.target_format is not None and s.target_format not in TARGET_FORMATS:
        raise HTTPException(400, f"target format: one of {', '.join(TARGET_FORMATS)}")
    if s.parallel_tracks is not None and s.parallel_tracks not in PARALLEL_CHOICES:
        raise HTTPException(400, f"tracks at once: one of {', '.join(map(str, PARALLEL_CHOICES))}")
    if s.rename_format is not None and s.rename_format not in RENAME_FORMATS:
        raise HTTPException(400, f"name format: one of {', '.join(RENAME_FORMATS)}")
    current = load_rules()
    merged = {k: getattr(current, k) for k in EDITABLE} | {k: v for k, v in s.model_dump().items() if v is not None}
    f = settings_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(merged))
    return asdict(load_rules())


# Folders: the Serato library and the folders the app uses (folders.py). The start page scans and connects; the
# settings change any of them later.

def library_dict(lib: serato.Library) -> dict:
    return {"path": str(lib.path), "display": folders.tilde(lib.path), "where": lib.where,
            "crates": lib.crates, "tracks": lib.tracks, "empty": lib.empty}


def folder_dict(p: Path | None, default: bool = False) -> dict | None:
    return None if p is None else {"path": str(p), "display": folders.tilde(p), "default": default, "exists": p.is_dir()}


@app.get("/api/folders")
def get_folders() -> dict:
    root = serato.current_dir()
    lib = None
    if root is not None:
        try:
            lib = library_dict(serato.inspect(root))
        except OSError:
            lib = {"path": str(root), "display": folders.tilde(root), "where": "", "crates": 0, "tracks": 0, "empty": True}
    return {
        "serato": lib,
        "add": folder_dict(folders.add_folder()),
        "downloads": folder_dict(folders.downloads(), folders.is_default("downloads")),
        "soulseek": folder_dict(folders.soulseek()),  # None: Soulseek off
        "soulseek_usual": folder_dict(folders.DEFAULT_SOULSEEK),  # SoulseekQt's usual folder, offered when turning it on
        "backup": folder_dict(mastering.backup_dir()),
    }


@app.post("/api/folders/scan")
async def scan_folders() -> dict:
    """Look for `_Serato_` in the usual places (the Music folder, external drives). Read-only."""
    libraries, looked = await run_in_threadpool(serato.scan)
    return {"libraries": [library_dict(lib) for lib in libraries], "looked": [folders.tilde(p) for p in looked]}


@app.post("/api/folders/pick")
async def pick_folder(kind: str) -> dict:
    """Open the Mac's folder dialog; for the Serato library, also say what the folder holds (or why it won't do)."""
    if kind not in folders.KEYS:
        raise HTTPException(400, "unknown folder")
    start = {"serato": Path.home() / "Music", "add": folders.add_folder(), "downloads": folders.downloads(),
             "soulseek": folders.soulseek() or folders.DEFAULT_SOULSEEK}[kind]
    prompts = {"serato": "Choose the _Serato_ folder, or the folder that holds it (Music, an external drive)",
               "add": "Choose the folder added tracks go to", "downloads": "Choose your downloads folder",
               "soulseek": "Choose Soulseek's downloads folder"}
    chosen = await run_in_threadpool(folders.pick_folder, prompts[kind], start)
    if chosen is None:
        return {"cancelled": True}
    out: dict = {"cancelled": False, "path": str(chosen), "display": folders.tilde(chosen)}
    if kind == "serato":
        try:
            out["library"] = library_dict(await run_in_threadpool(lambda: serato.inspect(serato.resolve_folder(chosen))))
        except (ValueError, OSError) as e:
            out["error"] = str(e)
    return out


@app.put("/api/folders")
def put_folders(body: dict) -> dict:
    """Change some folders (only the keys sent); null forgets one. Each is checked before anything is saved."""
    unknown = set(body) - set(folders.KEYS)
    if unknown:
        raise HTTPException(400, f"unknown folder: {', '.join(sorted(unknown))}")
    changes: dict[str, str | None] = {}
    for key, value in body.items():
        if value is None:
            changes[key] = None
        elif not isinstance(value, str):
            raise HTTPException(400, f"{key}: a folder path or null")
        elif key == "serato":
            if running():
                raise HTTPException(409, "A job is running: wait for it to end before changing the library")
            try:
                lib = serato.inspect(serato.resolve_folder(Path(value)))
            except (ValueError, OSError) as e:
                raise HTTPException(400, str(e))
            if lib.empty:
                raise HTTPException(400, "That library has no crates: it is empty")
            changes[key] = str(lib.path)
        else:
            if not Path(value).is_dir():
                raise HTTPException(400, f"{key}: {value} isn't a folder")
            changes[key] = value
    if changes.get("serato", "") is None and running():
        raise HTTPException(409, "A job is running: wait for it to end before changing the library")
    # Added tracks go into crates by path relative to their drive: the add folder must be on the library's drive
    library = Path(changes["serato"]) if changes.get("serato") else (serato.current_dir() if "serato" not in changes else None)
    add = changes["add"] if "add" in changes else (str(folders.add_folder() or "") or None)
    if library and add and not Path(add).resolve().is_relative_to(serato.drive_root(library)):
        raise HTTPException(400, "The add folder must be on the same drive as the Serato library")
    folders.save(**changes)
    return get_folders()


# Jobs

class Job:
    def __init__(self, kind: str, paths: list[Path], crate: str | None = None):
        self.id = uuid.uuid4().hex[:8]
        self.kind = kind
        self.paths = paths
        self.crate = crate  # the crate it was started from (the app shows its progress under it)
        self.done = 0
        self.current: str | None = None
        self.results: list[dict] = []  # {path, ok, message}
        self.running = True
        self.active: set[str] = set()  # tracks being worked on now (the app shows it on their row)
        self.pool: list[tuple[Future, str]] = []  # mastering: the futures in the order they were sent to the pool
        self.progress: MutableMapping = {}  # path: (step, fraction), written by the worker mastering it
        self.workers = DEMO_WORKERS if DEMO else load_rules().parallel_tracks  # tracks mastered at once, set when it starts
        self.work = None  # what it does, called with the job once its turn comes
        self.context: contextvars.Context | None = None  # the session of the request that queued it
        self.stopped: str | None = None  # why the job was stopped (Serato opened)

    def stop(self, why: str) -> None:
        """Tracks not started are dropped; a track being made stops before it writes (master.master_track)."""
        self.stopped = why
        for f, _ in self.pool:
            f.cancel()

    def working_on(self) -> list[str]:
        """The tracks being worked on now. In a pool, the futures marked running are the first ones sent; the pool
        marks one more running than it has workers (its call queue), so only the first `workers` count."""
        running = [path for f, path in self.pool if f.running()][: self.workers]
        return sorted(self.active | set(running))

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "crate": self.crate, "total": len(self.paths), "done": self.done,
                "current": self.current, "results": self.results, "running": self.running,
                "paths": [str(p) for p in self.paths], "active": self.working_on() if self.running else [],
                "progress": self.steps() if self.running else {}}

    def steps(self) -> dict:
        """Each active track's step and fraction done, as the worker last reported them."""
        try:
            seen = dict(self.progress)
        except Exception:  # the pool's shared dict is shutting down
            return {}
        return {p: list(seen[p]) for p in self.working_on() if p in seen}


# Jobs queue up (owner, 2026-12-14): mastering, restoring, replacing, adding. One runs at a time (memory: an 8 GB Mac),
# the next starts as it ends. A job that writes tracks waits while Serato is open or the library is being read again.
jobs: dict[Path | None, Job] = {}  # by demo session (None: the app): the job running, or the last one that ran
queues: dict[Path | None, list[Job]] = {}  # the jobs waiting their turn, in order
finished: dict[Path | None, list[Job]] = {}  # the last ones that ended, for the app to show their results
runners: set[Path | None] = set()  # sessions whose queue is being worked through
job_lock = threading.Lock()
FINISHED_KEPT = 10
NEEDS_SERATO_CLOSED = {"master", "undo", "replace"}  # adding writes a new file only, and waits for Serato to fill its crate


def running() -> bool:
    """A job running or waiting its turn."""
    session = workdir.session()
    j = jobs.get(session)
    return bool(j and j.running) or bool(queues.get(session))


def queued_paths() -> set[Path]:
    """Tracks a job running or waiting will still work on: not asked for twice."""
    session = workdir.session()
    out: set[Path] = set()
    j = jobs.get(session)
    if j and j.running and j.kind != "add":
        done = {r["path"] for r in j.results}
        out |= {p for p in j.paths if str(p) not in done}
    for q in queues.get(session, []):
        if q.kind != "add":
            out |= set(q.paths)
    return out


def not_queued(paths: list[Path]) -> list[Path]:
    """The tracks asked for that no job will work on yet; none left: refused."""
    taken = queued_paths()
    left = [p for p in paths if p not in taken]
    if not left:
        raise HTTPException(409, "already in the queue")
    return left


def wait_for_serato(j: Job) -> None:
    """Serato open, or the library being read again after it closed: the job waits (SeratoWatch)."""
    while not DEMO and (serato_watch.open or serato_watch.reading):
        j.current = "waiting for Serato to close"
        time.sleep(SERATO_POLL_S)
    j.current = None


def run_job(j: Job) -> None:
    session = workdir.session()
    try:
        if DEMO:
            if not demo_slot.acquire(blocking=False):
                j.current = "waiting for another visitor's job"
                demo_slot.acquire()
            j.current = None
        try:
            if j.kind in NEEDS_SERATO_CLOSED:
                wait_for_serato(j)
            j.workers = DEMO_WORKERS if DEMO else load_rules().parallel_tracks  # as set when its turn comes
            j.work(j)
        except Exception as e:  # a crash must end the job, not leave it "running" forever
            j.results.append({"path": None, "ok": False, "message": str(e)})
        finally:
            if DEMO:
                demo_slot.release()
    finally:
        j.current = None
        j.work = None
        with job_lock:
            j.running = False
            done = finished.setdefault(session, [])
            done.append(j)
            del done[:-FINISHED_KEPT]
            following = queues.get(session)
            if following:
                jobs[session] = following.pop(0)  # at once: the app never sees a gap between two jobs


def work_through(session: Path | None) -> None:
    """Run the session's jobs one after the other, until none is left."""
    while True:
        with job_lock:
            j = jobs.get(session)
            if not (j and j.running and j.work):
                runners.discard(session)  # in the lock: a job queued from now on starts a new runner
                if session is not None and sessions:
                    sessions.busy.discard(session.name)
                return
        j.context.run(run_job, j)  # never raises: run_job keeps a crash as the job's result


def start(kind: str, paths: list[Path], work, crate: str | None = None) -> dict:
    """Queue a job; it starts at once if nothing else runs."""
    session = workdir.session()
    j = Job(kind, paths, crate)
    j.work = work
    j.context = contextvars.copy_context()  # the job works in the session of the request that queued it
    with job_lock:
        current = jobs.get(session)
        if current and current.running:
            queues.setdefault(session, []).append(j)
        else:
            jobs[session] = j
        start_runner = session not in runners
        runners.add(session)
        if session is not None and sessions:
            sessions.busy.add(session.name)
    if start_runner:
        threading.Thread(target=work_through, args=(session,), daemon=True).start()
    return j.to_dict()


@app.get("/api/job")
def get_job() -> dict | None:
    """The job running (or the last one), the ones waiting their turn, and the last ones that ended."""
    session = workdir.session()
    with job_lock:
        j = jobs.get(session)
        queue = [q.to_dict() for q in queues.get(session, [])]
        ended = [f.to_dict() for f in finished.get(session, [])]
    return j.to_dict() | {"queue": queue, "finished": ended} if j else None


@app.delete("/api/job/{job_id}")
def drop_job(job_id: str) -> dict | None:
    """Take a job out of the queue, before its turn."""
    session = workdir.session()
    with job_lock:
        queue = queues.get(session, [])
        kept = [q for q in queue if q.id != job_id]
        if len(kept) == len(queue):
            raise HTTPException(404, "not in the queue (it may have started)")
        queues[session] = kept
    return get_job()


# Crates and tracks

@app.get("/api/state")
def get_state() -> dict:
    # what the watcher saw (not asked again here): Serato closed shows the reading at once, never the app in between
    return {"serato_running": serato_watch.open, "serato_reading": serato_watch.reading, "serato_dir": str(serato.current_dir() or "") or None,
            "settings": asdict(load_rules()), "defaults": asdict(Rules()), "backup_dir": str(mastering.backup_dir()),
            "crates_version": crates_version(), "demo": DEMO}


@app.get("/api/demo")
def get_demo() -> dict:
    """The demo's tracks and their licences (the about tab credits them)."""
    if not DEMO:
        raise HTTPException(404, "not the demo")
    return {"credits": demo.manifest()["credits"], "reset_after_min": demo.IDLE_S // 60}


def crates_version() -> str:
    """Changes whenever Serato (or Masterz) writes, adds or removes a crate, or a track waits for one: the app then
    reloads the crates and the open list. 195 file dates: about 1 ms."""
    root = serato.current_dir()
    files = (list((root / "Subcrates").glob("*.crate")) if root else []) + [adding.pending_file()]
    return str(hash(tuple((f.name, f.stat().st_mtime_ns) for f in files if f.exists())))


@app.get("/api/crates")
def get_crates() -> list[dict]:
    # modified: when Serato last wrote the crate file (adding or removing tracks; it sometimes rewrites several at once)
    try:
        texts = subtitles.load()
    except (OSError, ValueError):  # unreadable: the crates still show
        texts = {}
    return [{"name": c.name, "parts": c.parts, "count": len(serato.crate_tracks(c)), "modified": c.file.stat().st_mtime,
             "subtitle": texts.get(c.name, "")}
            for c in serato.list_crates()]


class SubtitleIn(BaseModel):
    crate: str
    subtitle: str


@app.put("/api/crates/subtitle")
def put_subtitle(body: SubtitleIn) -> dict:
    """Masterz's own text, in its own file: works with Serato open."""
    if body.crate not in {c.name for c in serato.list_crates()}:
        raise HTTPException(404, "no such crate")
    try:
        return {"subtitle": subtitles.save(body.crate, body.subtitle)}
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"subtitle not saved: {e}")


def crates_by_track() -> dict[Path, list[str]]:
    """Every crate each track is in (195 small files: a few ms)."""
    found: dict[Path, list[str]] = {}
    for c in serato.list_crates():
        for p in serato.crate_tracks(c):
            found.setdefault(p, []).append(c.name)
    return found


def track_row(path: Path, cache: dict, rules: Rules, left_alone: dict, crates: dict | None = None,
              waiting: list[str] | None = None, becomes: str | None = None) -> dict:
    row = {"path": str(path), "name": path.stem, "format": path.suffix.lower().lstrip("."), "exists": path.exists(),
           "crates": (crates or {}).get(path, []), "waiting_for": waiting or [],
           "becomes": becomes, "measured": False, "masterz": None, "stale": False, "has_backup": False, "replaced": False, "left_alone": None}
    if not row["exists"]:
        return row
    row["masterz"] = tags.read_masterz(path)
    row["stale"] = bool(row["masterz"]) and is_stale(row["masterz"], rules)  # made with settings that are no longer these
    row["left_alone"] = mastering.left_alone_reason(path, rules, left_alone)
    row["has_backup"] = mastering.has_original(path)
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
    position = {p: i for i, p in enumerate(paths, 1)}  # Serato's "#"; a track not in the crate file yet has none
    waiting: dict[Path, list[str]] = {}  # added in the app, waiting for Serato to close to go into their crate
    for item in adding.load_pending():
        waiting.setdefault(Path(item["path"]), []).append(item["crate"])
    paths += [p for p in adding.pending_under(crate) if p not in paths]
    heal(paths)  # tracks Serato rewrote the tags of: found by their audio, not measured again
    cache, rules, left_alone = load_cache(), load_rules(), mastering._load_left_alone()
    crates = crates_by_track()
    held = adding.held()
    return [track_row(p, cache, rules, left_alone, crates, waiting.get(p), held.get(p)) | {"position": position.get(p)}
            for p in paths]


class PathsIn(BaseModel):
    paths: list[str]


class JobIn(PathsIn):
    crate: str | None = None  # the crate it's started from


class AnalyseIn(PathsIn):
    crate: str


# Analysis: one shared queue (see analysis.py); paused while a job runs

analyses: dict[Path | None, Analysis] = {}  # by demo session (None: the app)


def current_analysis() -> Analysis:
    session = workdir.session()
    with job_lock:
        if session not in analyses:
            analyses[session] = Analysis(paused=lambda: bool(jobs.get(session) and jobs[session].running))
        return analyses[session]


def unmeasured() -> list[Path]:
    """Every track of every crate not measured yet (2,219 tracks: under 0.1 s)."""
    heal(crate_track_set())
    cache = load_cache()
    return sorted(p for p in crate_track_set() if p.exists() and cache_key(p) not in cache)


@app.get("/api/analysis")
def get_analysis() -> dict:
    """The queue, and each crate's share of it: [done, total] for the crates opened (a parent counts its subcrates'
    tracks too), or every crate once "analyse all" was asked; the tracks being measured, the failures, and how many
    tracks of the crates are neither measured nor asked for ("analyse all" shows while there are some), and the
    library's size and how much of it is measured (the start page and the sidebar read their state from these)."""
    snap = current_analysis().snapshot()
    cache = load_cache()
    library = [p for p in crate_track_set() if p.exists()]
    left = [p for p in library if cache_key(p) not in cache]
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
        "unqueued": len([p for p in left if p not in snap["wanted"]]),
        "library": len(library),
        "measured": len(library) - len(left),
    }


@app.post("/api/analyse")
def analyse(body: AnalyseIn) -> dict:
    """Add a crate's tracks to the queue (those already measured or asked for are skipped)."""
    heal(map(Path, body.paths))
    cache = load_cache()
    current_analysis().add([p for p in map(Path, body.paths) if p.exists() and cache_key(p) not in cache], body.crate)
    return get_analysis()


@app.post("/api/analyse/library")
def analyse_library() -> dict:
    """Every track not measured yet: once done, crates open without waiting."""
    current_analysis().add(unmeasured(), "library")
    return get_analysis()


def failed_result(error: str, paths: list[Path]) -> dict:
    """A measuring error ("path: reason") as a job result: the app shows the track's name, then the reason."""
    path = next((p for p in paths if error.startswith(f"{p}: ")), None)
    return {"path": str(path) if path else None, "ok": False, "message": error.removeprefix(f"{path}: ")}


@app.post("/api/master")
def master(body: JobIn) -> dict:
    if mastering.serato_running():
        raise HTTPException(409, "Serato is open: close it first")
    paths = not_queued([Path(p) for p in body.paths])

    def work(j: Job):
        rules = load_rules()  # the settings when its turn comes
        held = adding.held()  # not in Serato yet: mastered and converted in one go
        measured, errors = measure_all(paths)
        j.results += [failed_result(e, paths) for e in errors]
        j.current = f"{len(measured)} tracks, {j.workers} at a time"
        # The workers report each track's steps into a dict this process reads (a Manager: workers are processes)
        with Manager() as manager, ProcessPoolExecutor(j.workers) as pool:
            j.progress = manager.dict()
            futures = {}
            for m in measured:
                path = Path(m.path)
                if path in held:
                    f = pool.submit(workdir.call_in, workdir.session(), adding.convert_one, path, m, rules, held[path], j.progress)
                elif tags.read_masterz(path):  # mastered with other settings: made again from its original
                    f = pool.submit(workdir.call_in, workdir.session(), mastering.redo_one, path, rules, True, j.progress)
                else:
                    f = pool.submit(workdir.call_in, workdir.session(), mastering.master_one, path, m,
                                    classify(m, rules), rules, True, j.progress)
                futures[f] = m
            j.pool = [(f, m.path) for f, m in futures.items()]  # dicts keep the order they were sent in
            for future in as_completed(futures):
                m = futures[future]
                path = Path(m.path)
                if path in held and not future.cancelled():
                    outcome, message, after, left = future.result()
                    if outcome == "done":
                        new = Path(after["path"])
                        remember(new, after)
                        if left:
                            mastering.record_left_alone(new, left, rules)
                        adding.release(path, new)
                    j.results.append({"path": str(path), "ok": outcome == "done", "message": message})
                    j.done += 1
                    j.current = path.stem
                    continue
                outcome, value = ("failed", f"stopped: {j.stopped}") if future.cancelled() else future.result()
                if outcome == "done":
                    remember(path, value.after)
                    message = f"{value.lufs_before:.1f} → {value.lufs_after:.1f} LUFS"
                elif outcome == "restored":  # redo: the original suits the new settings as it is
                    remember(path, value.to_dict())
                    message = f"settings changed: original put back, {value.lufs:.1f} LUFS needs nothing"
                elif outcome == "left-alone":
                    mastering.record_left_alone(path, value, rules)
                    message = f"left as is: {value}"
                else:
                    message = value
                j.results.append({"path": str(path), "ok": outcome != "failed", "message": message})
                j.done += 1
                j.current = path.stem
        j.progress = {}  # the shared dict is gone with its manager
        into_crates(j)  # the tracks just converted

    return start("master", paths, work, body.crate)


@app.post("/api/undo")
def undo(body: JobIn) -> dict:
    if mastering.serato_running():
        raise HTTPException(409, "Serato is open: close it first")
    paths = not_queued([Path(p) for p in body.paths])

    def work(j: Job):
        for path in paths:
            j.current = path.stem
            j.active = {str(path)}
            if j.stopped:
                j.results.append({"path": str(path), "ok": False, "message": f"stopped: {j.stopped}"})
                j.done += 1
                continue
            try:
                message = replacing.undo_step(path)
                measure_all([path])
                j.results.append({"path": str(path), "ok": True, "message": message})
            except Exception as e:
                j.results.append({"path": str(path), "ok": False, "message": str(e)})
            j.done += 1

    return start("undo", paths, work, body.crate)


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
    filename: str | None = None  # the dropped file's name: its copy in ~/Downloads goes to the Trash once replaced
    repair: bool = False  # the owner accepted the repair proposed by the check
    crate: str | None = None  # the crate it's started from


@app.post("/api/replace")
def replace_apply(body: ReplaceIn) -> dict:
    if mastering.serato_running():
        raise HTTPException(409, "Serato is open: close it first")
    path = not_queued([crate_track(body.path)])[0]
    found = [f for f in replacing.incoming_dir().glob(f"{body.id}.*") if body.id.isalnum()]
    if not found:
        raise HTTPException(404, "the dropped file is gone: drop it again")
    new = found[0]

    def work(j: Job):
        rules = load_rules()
        j.current = path.stem
        j.active = {str(path)}
        measured, errors = measure_all([path])
        if not measured:
            raise mastering.MasterzError(f"the old track can't be measured: {errors}")
        try:
            r = replacing.replace_track(path, new, measured[0], rules, body.repair)
        except Exception as e:  # nothing was written
            j.results.append({"path": str(path), "ok": False, "message": f"not replaced: {e}"})
            j.done = 1
            return
        if body.filename:
            adding.trash_download(body.filename, new)
        new.unlink(missing_ok=True)
        remember(path, r.after)
        how = "kept as is" if r.lossless else f"lined up ({r.lag_ms:+.1f} ms, re-encoded)"
        # (a speed matched shows in the check; the log keeps the shift)
        m = Measurement(**{k: v for k, v in r.after.items() if k in Measurement.__dataclass_fields__})
        v = classify(m, rules)
        if v.redownload:
            message = f"replaced, {how}; not mastered: the new copy is on the re-download list too"
        elif not v.touched:
            message = f"replaced, {how}; {m.lufs:.1f} LUFS, nothing more to do"
        else:
            outcome, value = mastering.master_one(path, m, v, rules, progress=j.progress)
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

    return start("replace", [path], work, body.crate)


# Add a downloaded track to a crate: check it first (quality, duplicate), nothing written; then add and master

def clean_incoming() -> Path:
    incoming = replacing.incoming_dir()
    incoming.mkdir(parents=True, exist_ok=True)
    for f in incoming.iterdir():  # dropped files never applied
        if time.time() - f.stat().st_mtime > INCOMING_MAX_AGE_S:
            f.unlink(missing_ok=True)
    return incoming


def crate_exists(name: str) -> None:
    if name not in {c.name for c in serato.list_crates()}:
        raise HTTPException(404, "no such crate")


@app.post("/api/add/check")
async def add_check(crate: str, request: Request, format: str = "mp3") -> dict:
    """The picked file's bytes as the body, its name in `X-Filename` (URL-encoded); `format`: mp3, aiff or wav."""
    from urllib.parse import unquote

    crate_exists(crate)
    filename = Path(unquote(request.headers.get("x-filename", ""))).name
    drop_id = uuid.uuid4().hex[:12]
    new = clean_incoming() / f"{drop_id}{Path(filename).suffix.lower()[:6]}"
    new.write_bytes(await request.body())
    result = asdict(await run_in_threadpool(adding.check, new, filename, load_rules(), None, format))
    if not result["ok"]:
        new.unlink(missing_ok=True)
    return result | {"id": drop_id if result["ok"] else None, "filename": filename}


picked_files: set[Path] = set()  # chosen in the Mac's dialog: the only paths check_path reads
picked_source: dict[str, Path] = {}  # a checked file's id: where it was picked, the file that goes to the Trash once added


@app.post("/api/add/pick")
async def add_pick(crate: str) -> dict:
    """Open the Mac's file dialog on Soulseek's downloads; the files chosen (to check one by one)."""
    crate_exists(crate)
    paths = await run_in_threadpool(adding.pick_files, f"Add tracks to {crate.split('%%')[-1]}")
    picked_files.update(paths)
    return {"paths": [str(p) for p in paths]}


@app.post("/api/add/check_path")
async def add_check_path(crate: str, path: str, format: str = "mp3") -> dict:
    """Like /api/add/check, for a file chosen in the Mac's dialog."""
    crate_exists(crate)
    source = Path(path)
    if source not in picked_files or not source.is_file():
        raise HTTPException(404, "not a file picked in the dialog")
    drop_id = uuid.uuid4().hex[:12]
    new = clean_incoming() / f"{drop_id}{source.suffix.lower()[:6]}"
    await run_in_threadpool(shutil.copyfile, source, new)
    result = asdict(await run_in_threadpool(adding.check, new, source.name, load_rules(), None, format))
    if not result["ok"]:
        new.unlink(missing_ok=True)
    else:
        picked_source[drop_id] = source
    return result | {"id": drop_id if result["ok"] else None, "filename": source.name}


class AddItem(BaseModel):
    id: str
    filename: str


class AddIn(BaseModel):
    crate: str
    items: list[AddItem]
    format: str = "mp3"


@app.post("/api/add")
def add_apply(body: AddIn) -> dict:
    crate_exists(body.crate)
    files = []
    for item in body.items:
        found = [f for f in replacing.incoming_dir().glob(f"{item.id}.*") if item.id.isalnum()]
        if not found:
            raise HTTPException(404, f"{item.filename} is gone: pick it again")
        files.append((found[0], Path(item.filename).name, picked_source.pop(item.id, None)))

    def work(j: Job):
        rules = load_rules()
        for incoming, filename, source in files:
            j.current = Path(filename).stem
            try:
                added = adding.add_track(incoming, filename, rules, None, body.format)
            except Exception as e:  # nothing was written for this one
                j.results.append({"path": None, "ok": False, "message": f"{filename}: not added: {e}"})
                j.done += 1
                continue
            trashed = adding.trash_download(filename, incoming, source)
            incoming.unlink(missing_ok=True)
            adding.queue(body.crate, Path(added.path), added.becomes)
            j.results.append({"path": added.path, "ok": True,
                              "message": added.message + ("; the download went to the Trash" if trashed else "")})
            j.done += 1
        into_crates(j)

    return start("add", [f for f, _, _ in files], work, body.crate)


def into_crates(j: Job) -> None:
    """The waiting tracks, straight into their crates if Serato is closed."""
    for item in adding.apply_pending():
        if not item["ok"]:
            j.results.append({"path": item["path"], "ok": False, "message": f"not put in the crate: {item['message']}"})


@app.post("/api/add/keep")
def add_keep(body: PathsIn) -> dict:
    """Keep the format of tracks waiting to be converted: they go into Serato as they are (owner, 2026-12-22)."""
    paths = [Path(p) for p in body.paths]
    if set(paths) & queued_paths():
        raise HTTPException(409, "This track is being mastered")
    kept = [str(p) for p in paths if adding.release(p)]
    if not kept:
        raise HTTPException(404, "This track isn't waiting to be converted")
    failed = [i["message"] for i in adding.apply_pending() if not i["ok"]]
    if failed:
        raise HTTPException(500, f"not put in the crate: {failed[0]}")
    return {"kept": kept}


# Listening: waveform and audio of a track (the current file, or the original from the backup)

_wave_cache: dict[str, dict] = {}


def crate_track_set() -> set[Path]:
    """Tracks of the crates, and the ones added in the app waiting for their crate."""
    return {p for c in serato.list_crates() for p in serato.crate_tracks(c)} | {Path(i["path"]) for i in adding.load_pending()}


def audio_file(path: str, source: str) -> Path:
    """Only tracks of Serato crates, or their backup: the server never hands out other files."""
    p = Path(path)
    if p not in crate_track_set():
        raise HTTPException(404, "not a track of a Serato crate")
    # before: the backup, or the lossless original an MP3 was made from in one pass
    f = (mastering.backup_path(p) if mastering.backup_path(p).exists() else mastering.lossless_backup(p) or mastering.backup_path(p)) if source == "before" else p
    if not f.exists():
        raise HTTPException(404, "no such file" if source != "before" else "no backup for this track")
    return f


def waveform(f: Path) -> dict:
    """The track's waveform (measure.waveform), kept once made. In the demo, a track not mastered yet is a link to
    the library's original, whose waveform was made at build time: no decoding on the click."""
    key = cache_key(f)
    if key in _wave_cache:
        return _wave_cache[key]
    built = demo.built_waveform(f, sessions.library) if sessions else None
    out = _wave_cache[key] = built or measure_waveform(f)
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
