"""Measure many tracks (in parallel, cached) and write a Markdown + CSV report."""

import csv
import json
import os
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
    with CACHE_LOCK:
        cache = load_cache()
        cache.update(new)
        f = cache_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")  # written aside then swapped: a reader never sees half a file
        tmp.write_text(json.dumps(cache, indent=1, ensure_ascii=False))
        os.replace(tmp, f)


def measure_all(paths: list[Path], on_progress=lambda done, total, path: None) -> tuple[list[Measurement], list[str]]:
    """Measurements (cached by path, size and modification time) and the errors."""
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
                errors.append(f"{p}: {e}")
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
