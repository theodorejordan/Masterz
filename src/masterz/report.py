"""Measure many tracks (in parallel, cached) and write a Markdown + CSV report."""

import csv
import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from masterz.classify import AUTO, KEEP_DYNAMICS, MASTERED, REWORK, Rules, Verdict, classify
from masterz.measure import Measurement, measure

REPORTS_DIR = Path("reports")
CACHE_FILE = REPORTS_DIR / "measurements.json"
WORKERS = 3  # each worker holds one decoded track (about 130 MB): fine on 8 GB


def cache_key(path: Path) -> str:
    st = path.stat()
    return f"{path}|{st.st_size}|{int(st.st_mtime)}"


def load_cache() -> dict[str, dict]:
    return json.loads(CACHE_FILE.read_text()) if CACHE_FILE.exists() else {}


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
    with ProcessPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(measure, p): p for p in todo}
        for future in as_completed(futures):
            p = futures[future]
            done += 1
            try:
                results[p] = future.result()
                cache[cache_key(p)] = results[p].to_dict()
            except Exception as e:  # one broken file must not stop the report
                errors.append(f"{p}: {e}")
            on_progress(done, len(paths), p)
    REPORTS_DIR.mkdir(exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, indent=1, ensure_ascii=False))
    return [results[p] for p in paths if p in results], errors


def fmt(x: float) -> str:
    return f"{x:+.1f}" if x > 0 else f"{x:.1f}"


def row(m: Measurement, v: Verdict) -> str:
    return (f"| {Path(m.path).stem} | {m.lufs:.1f} | {fmt(m.true_peak)} | {m.plr:.1f} | {m.lra:.1f} | "
            f"{m.quality} | {m.cutoff_khz:.1f} | {fmt(v.gain_db) if v.gain_db else ''} | "
            f"{v.limit_db:.1f} | {', '.join(v.flags)} |")


HEADER = ("| Track | LUFS | True peak | PLR | LRA | Quality | Cutoff kHz | Gain | Limiting | Flags |\n"
          "|---|---|---|---|---|---|---|---|---|---|")

SECTIONS = [
    (MASTERED, "Already mastered: left untouched"),
    (AUTO, "Auto: gain + up to 3 dB of limiting"),
    (REWORK, "Rework: 3 to 6 dB of limiting, you choose full target or keep dynamics"),
    (KEEP_DYNAMICS, "Keep dynamics: would need over 6 dB of limiting, stops at 3 dB"),
]


def write_report(name: str, measured: list[Measurement], errors: list[str], rules: Rules = Rules()) -> Path:
    pairs = sorted(((m, classify(m, rules)) for m in measured), key=lambda p: p[0].lufs)
    counts = Counter(v.verdict for _, v in pairs)
    lines = [
        f"# Masterz report: {name}",
        "",
        f"{date.today()} · {len(pairs)} tracks · target {rules.target_lufs} LUFS ± {rules.tolerance_lu}, "
        f"ceiling {rules.ceiling_dbtp} dBTP. Limiting is an upper estimate (decoded MP3 overshoot counts as peak).",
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
        w.writerow(["path", "verdict", "flags", "gain_db", "limit_db", *Measurement.__dataclass_fields__, "plr", "quality"])
        for m, v in pairs:
            w.writerow([m.path, v.verdict, " ".join(v.flags), v.gain_db, v.limit_db, *m.to_dict().values()])
    return md
