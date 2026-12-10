"""The hosted demo (docs/DECISIONS.md > Showcase): the same app, on a demo library, one copy per visitor.

`MASTERZ_DEMO=1` turns it on. Each visitor gets a session (a cookie) and a folder of their own:

    <sessions>/<id>/Music/        the demo tracks (symlinks to the read-only originals: instant, no space used;
                                  mastering writes a new file and swaps it in, so the originals are never touched)
    <sessions>/<id>/_Serato_/     crates written for this folder (Serato stores paths from the drive's root)
    <sessions>/<id>/reports/      folder settings, measurements (copied from the build: crates open at once), settings
    <sessions>/<id>/backup/       originals of the tracks mastered, for Undo

A session left alone for an hour is deleted; a visitor coming back with the same cookie gets a fresh copy under the
same id (so the paths the open page holds still work). The server only works on one track at a time (server.py).

The demo library itself is built once, before deploying: `masterz demo build` (demo/tracks.json → demo/library/).
"""

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from masterz import workdir
from masterz.report import PROJECT_DIR

DEMO_DIR = PROJECT_DIR / "demo"
LIBRARY = DEMO_DIR / "library"  # built by `masterz demo build`: tracks/, library.json
SESSIONS = Path(os.environ.get("MASTERZ_DEMO_SESSIONS", "/tmp/masterz-demo"))
COOKIE = "masterz_demo"
IDLE_S = 3600  # a session left alone this long is deleted
MAX_SESSIONS = 40  # past this, the session idle the longest goes first
SWEEP_S = 300
SESSION_ID = re.compile(r"^[0-9a-f]{32}$")
# Not in the demo: they reach the visitor's own disk (folders, downloads) or need a file to drop (phase 2)
BLOCKED = ("/api/folders/scan", "/api/folders/pick", "/api/add", "/api/replace")


def enabled() -> bool:
    return os.environ.get("MASTERZ_DEMO") == "1"


def manifest() -> dict:
    return json.loads((LIBRARY / "library.json").read_text())


def built_waveform(f: Path, library: Path = LIBRARY) -> dict | None:
    """The waveform made at build time, when `f` is still a link to one of the library's tracks (not mastered yet).
    One file per track (about 400 KB): a click reads only its own."""
    original = f.resolve()
    if not f.is_symlink() or original.parent != (library / "tracks").resolve():
        return None
    built = library / "waveforms" / f"{original.name}.json"
    return json.loads(built.read_text()) if built.exists() else None


# Sessions

class Sessions:
    def __init__(self, root: Path = SESSIONS, library: Path = LIBRARY):
        self.root = root
        self.library = library
        self.lock = threading.Lock()
        self.seen: dict[str, float] = {}  # id → last request
        self.busy: set[str] = set()  # ids with a job running: never swept

    def folder(self, sid: str) -> Path:
        return self.root.resolve() / sid

    def open(self, sid: str) -> Path:
        """The session's folder, made (again) if it isn't there."""
        with self.lock:
            folder = self.folder(sid)
            if not (folder / "reports" / "folders.json").exists():
                shutil.rmtree(folder, ignore_errors=True)
                self._make(folder)
            self.seen[sid] = time.time()
            if len(self.seen) > MAX_SESSIONS:
                self._drop(sorted(self.seen, key=self.seen.get)[: len(self.seen) - MAX_SESSIONS], keep=sid)
            return folder

    def _make(self, folder: Path) -> None:
        data = json.loads((self.library / "library.json").read_text())
        music = folder / "Music"
        music.mkdir(parents=True)
        for f in (self.library / "tracks").iterdir():
            if not f.name.startswith("."):
                # A symlink, not a hard link: on Fly.io the disk is an overlayfs, where a hard link to a file of the
                # image first copies the whole file (820 MB for the first visitor after each wake-up, about a minute).
                # https://docs.kernel.org/filesystems/overlayfs.html
                os.symlink(f.resolve(), music / f.name)
        subcrates = folder / "_Serato_" / "Subcrates"
        subcrates.mkdir(parents=True)
        for name, files in data["crates"].items():
            (subcrates / f"{name}.crate").write_bytes(crate_bytes([music / n for n in files]))
        reports = folder / "reports"
        reports.mkdir()
        cache = {}
        for name, m in data["measurements"].items():
            p = music / name
            st = p.stat()
            cache[f"{p}|{st.st_size}|{int(st.st_mtime)}"] = m | {"path": str(p)}  # report.cache_key
        (reports / "measurements.json").write_text(json.dumps(cache))
        (reports / "folders.json").write_text(json.dumps({"serato": str(folder / "_Serato_")}))  # written last: "ready"

    def _drop(self, sids: list[str], keep: str | None = None) -> None:
        for sid in sids:
            if sid != keep and sid not in self.busy:
                self.seen.pop(sid, None)
                shutil.rmtree(self.folder(sid), ignore_errors=True)

    def sweep(self) -> None:
        with self.lock:
            now = time.time()
            self._drop([s for s, t in self.seen.items() if now - t > IDLE_S])
            if self.root.is_dir():  # left by an earlier run of the server
                for f in self.root.iterdir():
                    if f.name not in self.seen:
                        shutil.rmtree(f, ignore_errors=True)

    def sweep_forever(self) -> None:
        while True:
            time.sleep(SWEEP_S)
            try:
                self.sweep()
            except Exception:  # never stop sweeping
                pass


def _tag(name: str, payload: bytes) -> bytes:
    return name.encode("ascii") + len(payload).to_bytes(4, "big") + payload


def crate_bytes(paths: list[Path]) -> bytes:
    """A Serato crate (serato.py reads it): paths from the drive's root, without the first slash."""
    header = _tag("vrsn", "1.0/Serato ScratchLive Crate".encode("utf-16-be")) + _tag("ovct", _tag("tvcn", "song".encode("utf-16-be")))
    return header + b"".join(_tag("otrk", _tag("ptrk", str(p).lstrip("/").encode("utf-16-be"))) for p in paths)


class Middleware:
    """Pure ASGI (https://asgi.readthedocs.io/en/latest/specs/www.html): finds the visitor's session from the cookie
    (or starts one), and runs the request inside it. A context variable set here reaches the endpoint, its thread
    pool, and whatever it starts with copy_context()."""

    def __init__(self, app, sessions: Sessions):
        self.app = app
        self.sessions = sessions

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/assets"):
            return await self.app(scope, receive, send)
        path, method = scope["path"], scope["method"]
        if path.startswith(BLOCKED) or (path == "/api/folders" and method != "GET"):
            return await _json(send, 403, {"detail": "Not in the demo: download Masterz to use it on your own library"})
        headers = dict(scope["headers"])
        sid = _cookie(headers.get(b"cookie", b"").decode("latin-1"))
        new = sid is None
        sid = sid or secrets.token_hex(16)
        from starlette.concurrency import run_in_threadpool

        folder = await run_in_threadpool(self.sessions.open, sid)
        secure = headers.get(b"x-forwarded-proto") == b"https"

        async def send_cookie(message):
            if new and message["type"] == "http.response.start":
                value = f"{COOKIE}={sid}; Path=/; HttpOnly; SameSite=Lax" + ("; Secure" if secure else "")
                message = message | {"headers": [*message.get("headers", []), (b"set-cookie", value.encode())]}
            await send(message)

        with workdir.use(folder):
            await self.app(scope, receive, send_cookie)


def _cookie(header: str) -> str | None:
    for part in header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE and SESSION_ID.match(value):
            return value
    return None


async def _json(send, status: int, body: dict) -> None:
    data = json.dumps(body).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode())]})
    await send({"type": "http.response.body", "body": data})


# Building the demo library (once, before deploying): demo/tracks.json + demo/source/ → demo/library/

KINDS = ("mp3", "wav", "aiff", "fake-320", "mp3-128")  # what a source track becomes in the demo


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def make_track(source: Path, dest: Path, kind: str) -> None:
    """One demo file from its source. `fake-320`: encoded at 128 kbps then again at 320 (what the app flags as a
    fake: the treble stops at 16 kHz); `mp3-128`: a real low-bitrate MP3. An MP3 source kept as MP3 is copied as is."""
    tmp = dest.with_name(f".{dest.name}.tmp{dest.suffix}")
    if kind == "mp3" and source.suffix.lower() == ".mp3":
        shutil.copyfile(source, tmp)
    elif kind == "mp3":
        _ffmpeg("-i", str(source), "-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "320k", str(tmp))
    elif kind == "mp3-128":
        _ffmpeg("-i", str(source), "-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "128k", str(tmp))
    elif kind == "fake-320":
        low = dest.with_name(f".{dest.name}.low.mp3")
        _ffmpeg("-i", str(source), "-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "128k", str(low))
        _ffmpeg("-i", str(low), "-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", "320k", str(tmp))
        low.unlink()
    elif kind in ("wav", "aiff"):
        codec = "pcm_s16le" if kind == "wav" else "pcm_s16be"
        _ffmpeg("-i", str(source), "-map", "0:a:0", "-map_metadata", "-1", "-c:a", codec, "-ar", "44100", str(tmp))
    else:
        raise ValueError(f"unknown kind {kind}: {', '.join(KINDS)}")
    os.replace(tmp, dest)


def file_name(t: dict) -> str:
    ext = {"wav": ".wav", "aiff": ".aiff"}.get(t["kind"], ".mp3")
    name = f"{t['artist']} - {t['title']}".replace("/", "-").replace(":", " ")
    return " ".join(re.sub(r'[<>"|?*\\\x00-\x1f]', "", name).split()) + ext


def build(source_dir: Path = DEMO_DIR / "source", plan: Path = DEMO_DIR / "tracks.json", out: Path = LIBRARY) -> dict:
    """demo/library/: the tracks (read-only), library.json (crates, measurements, credits), waveforms/."""
    from masterz.measure import measure, waveform

    tracks = json.loads(plan.read_text())
    staging = out.with_name(out.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    (staging / "tracks").mkdir(parents=True)
    crates: dict[str, list[str]] = {}
    credits = []
    files = []
    for t in tracks:
        name = file_name(t)
        dest = staging / "tracks" / name
        make_track(source_dir / t["file"], dest, t["kind"])
        dest.chmod(0o444)
        files.append(dest)
        for crate in t["crates"]:
            crates.setdefault(crate, []).append(name)
        credits.append({k: t.get(k) for k in ("artist", "title", "release", "label", "year", "licence", "licence_url",
                                              "source_page")} | {"file": name})
    with ProcessPoolExecutor() as pool:
        measured = dict(zip((f.name for f in files), pool.map(measure, files)))
        waves = dict(zip((f.name for f in files), pool.map(waveform, files)))
    data = {"crates": crates, "measurements": {n: m.to_dict() for n, m in measured.items()}, "credits": credits}
    (staging / "library.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
    # The player's waveforms, so a click shows one at once: one file per track, apart from library.json (read at
    # every new session)
    (staging / "waveforms").mkdir()
    for name, wave in waves.items():
        (staging / "waveforms" / f"{name}.json").write_text(json.dumps(wave))
    shutil.rmtree(out, ignore_errors=True)
    os.replace(staging, out)
    return data
