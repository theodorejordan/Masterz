"""Measure many tracks (in parallel, cached) and write a Markdown + CSV report."""

import csv
import hashlib
import json
import os
import subprocess
import threading
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from masterz.classify import BRING_UP, IN_RANGE, LOUD, TURN_DOWN, Rules, Verdict, classify
from masterz import workdir
from masterz.measure import Measurement, measure

PROJECT_DIR = Path(__file__).resolve().parents[2]
REPORTS_DIR = PROJECT_DIR / "reports"  # git-ignored: reports, measurement cache, app settings
CACHE_FILE = REPORTS_DIR / "measurements.json"
WORKERS = 4  # measuring streams the audio (little memory); 4 = the M1's fast cores: 0.74 s/track vs 0.88 with 3, no gain past 4


def cache_key(path: Path) -> str:
    st = path.stat()
    return f"{path}|{st.st_size}|{int(st.st_mtime)}"


# Serato rewrites a track's tags (cues, play count, analysis), mostly when it quits: its date changes, not its audio.
# Each measurement also keeps an id of the audio alone (tags left out), so such a file is recognised without being
# measured again (owner, 2026-12-14): `heal` gives it its new cache key.
AUDIO_ID_SAMPLES = 8  # pieces of the audio read, spread over it
AUDIO_ID_PIECE = 8192  # bytes each: a mastered file differs everywhere, a piece is plenty


def audio_region(path: Path) -> tuple[int, int] | None:
    """Where the audio bytes are (start, end), tags left out; None for a format we can't tell (FLAC, M4A)."""
    suffix = path.suffix.lower()
    size = path.stat().st_size
    with open(path, "rb") as f:
        if suffix == ".mp3":
            head = f.read(10)
            start = 10 + ((head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9]) + (10 if head[5] & 0x10 else 0) \
                if head[:3] == b"ID3" else 0
            end = size
            f.seek(max(0, end - 128))
            if f.read(3) == b"TAG":  # ID3v1 at the end
                end -= 128
            f.seek(max(0, end - 32))
            footer = f.read(32)
            if footer[:8] == b"APETAGEX":  # APEv2 at the end: its size counts the footer, not the header
                end -= int.from_bytes(footer[12:16], "little") + (32 if footer[23] & 0x80 else 0)
            return (start, end) if start < end else None
        if suffix in (".wav", ".aif", ".aiff"):
            head = f.read(12)
            big = head[:4] == b"FORM"
            wanted = b"SSND" if big else b"data"
            i = 12
            while i + 8 <= size:
                f.seek(i)
                chunk = f.read(8)
                n = int.from_bytes(chunk[4:8], "big" if big else "little")
                if chunk[:4] == wanted:
                    return i + 8, min(size, i + 8 + n)
                i += 8 + n + (n & 1)
    return None


def audio_id(path: Path) -> str | None:
    """An id of the audio alone: its length and pieces spread over it. The same whatever the tags say."""
    try:
        region = audio_region(path)
    except (OSError, IndexError):
        return None
    if not region:
        return None
    start, end = region
    h = hashlib.sha1(str(end - start).encode())
    with open(path, "rb") as f:
        for i in range(AUDIO_ID_SAMPLES):
            f.seek(start + (end - start - AUDIO_ID_PIECE) * i // (AUDIO_ID_SAMPLES - 1) if end - start > AUDIO_ID_PIECE else start)
            h.update(f.read(min(AUDIO_ID_PIECE, end - start)))
    return h.hexdigest()[:20]


_ids: dict[str, str | None] = {}  # audio ids by cache key: a file is read once while its date doesn't change


def audio_id_cached(path: Path) -> str | None:
    key = cache_key(path)
    if key not in _ids:
        _ids[key] = audio_id(path)
    return _ids[key]


CACHE_LOCK = threading.Lock()  # the app's analysis queue and its jobs write the cache from several threads


def cache_file() -> Path:
    return workdir.in_session("reports/measurements.json", CACHE_FILE)


def load_cache() -> dict[str, dict]:
    f = cache_file()
    return json.loads(f.read_text()) if f.exists() else {}


def save_measurements(new: dict[str, dict]) -> None:
    """Add measurements (by cache key) to the cache file, keeping what others wrote meanwhile."""
    if not new:
        return
    for key, entry in new.items():  # the audio's id, read from the file the measurement was made from
        if "audio" not in entry:
            p = Path(key.rsplit("|", 2)[0])
            if p.exists() and cache_key(p) == key:
                entry["audio"] = audio_id_cached(p)
    with CACHE_LOCK:
        cache = load_cache()
        cache.update(new)
        f = cache_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")  # written aside then swapped: a reader never sees half a file
        tmp.write_text(json.dumps(cache, indent=1, ensure_ascii=False))
        os.replace(tmp, f)


def heal(paths, on_progress=lambda done, total: None) -> list[Path]:
    """Tracks not found in the cache under their current key whose audio was measured before (Serato rewrote their
    tags, or the file was moved): their measurement is copied to the new key. Returns the tracks still unmeasured."""
    cache = load_cache()
    missing = [p for p in paths if p.exists() and cache_key(p) not in cache]
    if not missing:
        return []
    by_audio = {v["audio"]: v for v in cache.values() if v.get("audio")}
    found, left = {}, []
    for i, p in enumerate(missing):
        known = by_audio.get(audio_id_cached(p)) if by_audio else None
        if known:
            found[cache_key(p)] = known | {"path": str(p)}
        else:
            left.append(p)
        on_progress(i + 1, len(missing))
    save_measurements(found)
    return left


def backfill_audio_ids() -> int:
    """Measurements made before audio ids existed get one, from the file if it hasn't changed since. Once."""
    cache = load_cache()
    new = {}
    for key, entry in cache.items():
        if "audio" in entry:
            continue
        p = Path(key.rsplit("|", 2)[0])
        try:
            if p.exists() and cache_key(p) == key:
                new[key] = entry | {"audio": audio_id_cached(p)}
        except OSError:
            pass
    save_measurements(new)
    return len(new)


def why_not_measured(e: Exception) -> str:
    """The reason in words: a failed ffmpeg or ffprobe would give its whole command line."""
    if isinstance(e, subprocess.CalledProcessError):
        return "the file can't be read: it may be damaged or incomplete"
    return str(e)


def measure_all(paths: list[Path], on_progress=lambda done, total, path: None) -> tuple[list[Measurement], list[str]]:
    """Measurements (cached by path, size and modification time, or found by their audio) and the errors."""
    heal(paths)
    cache = load_cache()
    results: dict[Path, Measurement] = {}
    errors = []
    todo = []
    for p in paths:
        key = cache_key(p)
        if key in cache:
            fields = {k: v for k, v in cache[key].items() if k in Measurement.__dataclass_fields__}
            results[p] = Measurement(**fields)
        else:
            todo.append(p)
    done = len(results)
    new = {}
    with ProcessPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(measure, p): p for p in todo}
        for future in as_completed(futures):
            p = futures[future]
            done += 1
            try:
                results[p] = future.result()
                new[cache_key(p)] = results[p].to_dict()
            except Exception as e:  # one broken file must not stop the report
                errors.append(f"{p}: {why_not_measured(e)}")
            on_progress(done, len(paths), p)
    save_measurements(new)
    return [results[p] for p in paths if p in results], errors


def remember(path: Path, measurement: dict) -> None:
    """Cache a measurement made elsewhere (the file Masterz just wrote), so it isn't decoded again."""
    save_measurements({cache_key(path): measurement})


def fmt(x: float) -> str:
    return f"{x:+.1f}" if x > 0 else f"{x:.1f}"


def row(m: Measurement, v: Verdict) -> str:
    return (f"| {Path(m.path).stem} | {m.lufs:.1f} | {fmt(m.true_peak)} | {m.plr:.1f} | {m.lra:.1f} | "
            f"{m.quality} | {m.cutoff_khz:.1f} | {fmt(v.gain_db) if v.gain_db else ''} | {', '.join(v.flags)} |")


HEADER = ("| Track | LUFS | True peak | PLR | LRA | Quality | Cutoff kHz | Planned gain | Flags |\n"
          "|---|---|---|---|---|---|---|---|---|")

SECTIONS = [
    (IN_RANGE, "In range: left untouched"),
    (TURN_DOWN, "Turn down: gain only (lossless for MP3)"),
    (BRING_UP, "Bring up: gain + at most 3 dB of limiting, as close to the target as that allows"),
    (LOUD, "Louder than the target, left untouched (turning down is off)"),
]


def write_report(name: str, measured: list[Measurement], errors: list[str], rules: Rules = Rules()) -> Path:
    pairs = sorted(((m, classify(m, rules)) for m in measured), key=lambda p: p[0].lufs)
    counts = Counter(v.verdict for _, v in pairs)
    lines = [
        f"# Masterz report: {name}",
        "",
        f"{date.today()} · {len(pairs)} tracks · target {rules.target_lufs} LUFS ± {rules.tolerance_lu}, "
        f"ceiling {rules.ceiling_dbtp} dBTP. A track brought up may stop short of the target (limiting budget).",
        "",
        "PLR = true peak minus loudness (room left for the punch). LRA = loudness range. "
        "Cutoff = highest frequency with real content.",
        "",
        "| Verdict | Tracks |",
        "|---|---|",
        *[f"| {title} | {counts[key]} |" for key, title in SECTIONS],
        "",
    ]
    redownload = [(m, v) for m, v in pairs if v.redownload]
    lines += [f"## Re-download list ({len(redownload)})", "", HEADER, *[row(m, v) for m, v in redownload], ""]
    for key, title in SECTIONS:
        rows = [row(m, v) for m, v in pairs if v.verdict == key]
        lines += [f"## {title} ({len(rows)})", "", HEADER, *rows, ""]
    if errors:
        lines += ["## Errors", "", *[f"- {e}" for e in errors], ""]

    REPORTS_DIR.mkdir(exist_ok=True)
    safe = name.replace("/", "-").replace(os.sep, "-")
    md = REPORTS_DIR / f"{safe}.md"
    md.write_text("\n".join(lines))
    with open(REPORTS_DIR / f"{safe}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["path", "verdict", "flags", "gain_db", *Measurement.__dataclass_fields__, "plr", "quality"])
        for m, v in pairs:
            w.writerow([m.path, v.verdict, " ".join(v.flags), v.gain_db, *m.to_dict().values()])
    return md
