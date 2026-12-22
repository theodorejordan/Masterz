"""Master one track in place, safely: plan → process → checks → backup → replace. And undo.

Order of safety:
1. Serato must be closed (it rewrites its database and tags when it quits).
2. The new file is built next to the original under a hidden temporary name, then checked:
   timing identical to the original (for players that read MP3 gapless info and for those that don't),
   loudness and true peak as planned, every tag frame still there.
3. Only then: the original is copied to the backup folder (checked byte for byte), and the new file replaces it
   in one step (`os.replace`). The backup folder keeps the same sub-paths, and a log of every change (for undo).
"""

import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Callable, MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path

import numpy as np
import pyloudnorm

from masterz import audio_io, tags, workdir
from masterz.classify import MIN_BRING_UP_DB as MIN_USEFUL_GAIN_DB
from masterz.classify import MP3GAIN_STEP_DB, TURN_DOWN, Rules, Verdict, bring_up_aim, classify, is_stale, recipe
from masterz.limiter import db, limit, true_peak_envelope
from masterz.measure import Measurement, measure
from masterz.report import REPORTS_DIR, cache_key

BACKUP_DIR = Path.home() / "Masterz Backup"  # outside ~/Music, so no DJ software imports it by mistake
LOG_FILE = BACKUP_DIR / "log.jsonl"
VERSION = 1
LIMITER_CEILING_DB = -1.7  # before encoding; MP3 encoding adds 0.3–0.6 dB of overshoot, checked against Rules.ceiling_dbtp (owner, 2026-12-14: was −1.3, 7 bring-ups of 8 were made twice)
CEILING_STEP_DB = 0.2  # extra margin when the encoded file overshoots
MAX_TRIES = 3
TIMING_WINDOW_S = 20



class MasterzError(Exception):
    pass


# Progress of the track being mastered, step by step (owner, 2026-12-07: a real bar on its row). The steps and the share
# of the work each one ends at, measured roughly on a 6-minute MP3 (bring up: encoding and the timing check are the
# long ones). A shared dict (from the server's process pool) gets `path: (step, fraction)`.
_report: ContextVar[Callable[[str, float], None] | None] = ContextVar("masterz_progress", default=None)
MP3GAIN_MISSING = "mp3gain isn't installed: it turns MP3s down without re-encoding. Install it with: brew install mp3gain"


def report(step: str, fraction: float) -> None:
    if (f := _report.get()) is not None:
        f(step, fraction)


@contextmanager
def progress_into(shared: MutableMapping | None, key: str):
    """Report this track's steps into `shared[key]` as (step, fraction), never going back."""
    if shared is None:
        yield
        return
    best = [0.0]

    def put(step: str, fraction: float) -> None:
        best[0] = max(best[0], fraction)
        try:
            shared[key] = (step, round(best[0], 3))
        except Exception:  # the server's dict went away: the job ended, mastering carries on
            pass

    token = _report.set(put)
    try:
        yield
    finally:
        _report.reset(token)


class LeftAlone(MasterzError):
    """Checked and deliberately not changed (shown with its reason, not as an error)."""


LEFT_ALONE_FILE = REPORTS_DIR / "left_alone.json"


def backup_dir() -> Path:
    return workdir.in_session("backup", BACKUP_DIR)


def log_file() -> Path:
    return workdir.in_session("backup/log.jsonl", LOG_FILE)


def left_alone_file() -> Path:
    return workdir.in_session("reports/left_alone.json", LEFT_ALONE_FILE)


def _left_alone_key(path: Path, rules: Rules) -> str:
    # The decision depends on the file and on the settings: changing either makes the track worth a new try.
    return f"{cache_key(path)}|{rules.target_lufs}|{rules.limit_budget_db}|{rules.punch_floor_db}"


def _load_left_alone() -> dict:
    try:
        return json.loads(left_alone_file().read_text())
    except (OSError, ValueError):
        return {}


def record_left_alone(path: Path, reason: str, rules: Rules) -> None:
    data = _load_left_alone()
    data[str(path)] = {"key": _left_alone_key(path, rules), "reason": reason,
                       "date": datetime.now().isoformat(timespec="seconds")}
    f = left_alone_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=1, ensure_ascii=False))


def left_alone_reason(path: Path, rules: Rules, data: dict | None = None) -> str | None:
    entry = (data if data is not None else _load_left_alone()).get(str(path))
    return entry["reason"] if entry and entry["key"] == _left_alone_key(path, rules) else None


@dataclass
class Result:
    path: str
    mode: str  # the verdict acted on: "bring-up" or "turn-down"
    gain_db: float
    max_reduction_db: float  # deepest gain reduction of the limiter (0 when turned down)
    lufs_before: float
    lufs_after: float
    true_peak_before: float
    true_peak_after: float
    backup: str
    date: str
    after: dict  # the new file's measurement, for the cache


def serato_running() -> bool:
    if workdir.session() is not None:  # the hosted demo: no Serato there
        return False
    try:
        return subprocess.run(["pgrep", "-xq", "Serato DJ Pro"]).returncode == 0
    except FileNotFoundError:  # no pgrep: not a Mac
        return False


def bring_up_audio(audio: np.ndarray, sample_rate: int, wish_db: float, rules: Rules, ceiling_db: float):
    """(audio, gain dB, deepest gain reduction dB). Up to `bring_up_aim` (target or punch floor), with at most
    `limit_budget_db` of limiting. The limiting first brings the peaks under the ceiling, what's left raises the loudness."""
    meter = pyloudnorm.Meter(sample_rate)
    aim = bring_up_aim(rules)
    peaks = true_peak_envelope(audio)  # once: it scales with the gain
    cap = ceiling_db + rules.limit_budget_db - db(float(peaks.max()))  # more gain would need more limiting
    if cap < MIN_USEFUL_GAIN_DB:
        raise LeftAlone(f"its peaks are already high: bringing it up would need more than {rules.limit_budget_db} dB of limiting")
    gain = min(wish_db, cap)
    for i in range(3):  # limiting lowers the loudness a little: aim again, within the cap
        report(f"limiting {i + 1}/3", 0.1 + 0.08 * i)
        g = 10 ** (gain / 20)
        out, reduction = limit(audio * g, sample_rate, ceiling_db, peaks=peaks * g)
        lufs = meter.integrated_loudness(out)
        if lufs > aim + 0.1:
            gain -= lufs - aim
        elif lufs < aim - 0.1 and gain < cap - 0.05:
            gain = min(cap, gain + aim - lufs)
        else:
            break
    return out, gain, reduction


def write_bring_up(path: Path, tmp: Path, m: Measurement, v: Verdict, rules: Rules):
    report("decoding", 0.02)
    audio, sample_rate = audio_io.decode(path)
    ceiling = LIMITER_CEILING_DB
    for _ in range(MAX_TRIES):
        out, gain, reduction = bring_up_audio(audio, sample_rate, v.gain_db, rules, ceiling)
        report("encoding", 0.35)
        if path.suffix.lower() == ".mp3":
            layout = audio_io.mp3_layout(path)
            to_encode, header = audio_io.prepare_mp3(out, layout)
            tmp.write_bytes(audio_io.build_mp3(audio_io.encode_mp3(to_encode, sample_rate, header, tmp), layout))
        else:
            layout = audio_io.pcm_layout(path)
            tmp.write_bytes(audio_io.build_pcm(path.read_bytes(), layout, audio_io.to_pcm(out, layout)))
        report("measuring", 0.6)
        after = measure(tmp)
        if after.lufs - m.lufs < MIN_USEFUL_GAIN_DB:
            raise LeftAlone(f"it would only gain {after.lufs - m.lufs:+.1f} LU with {rules.limit_budget_db} dB of "
                            f"limiting: not worth a re-encode")
        if after.true_peak <= rules.ceiling_dbtp:
            return after, gain, reduction
        ceiling -= after.true_peak - rules.ceiling_dbtp + CEILING_STEP_DB  # lower by the overshoot seen
    raise MasterzError(f"true peak {after.true_peak} dBTP stays above {rules.ceiling_dbtp}")


def write_turn_down(path: Path, tmp: Path, m: Measurement, v: Verdict):
    """Gain down only. MP3: mp3gain changes each frame's gain field, no re-encoding (lossless, timing untouched)."""
    if path.suffix.lower() == ".mp3":
        if shutil.which("mp3gain") is None:
            raise MasterzError(MP3GAIN_MISSING)
        report("turning down", 0.05)
        shutil.copyfile(path, tmp)
        steps = round(v.gain_db / MP3GAIN_STEP_DB)
        subprocess.run(["mp3gain", "-g", str(steps), "-s", "s", "-c", "-q", str(tmp)], capture_output=True, check=True)
        report("measuring", 0.2)
        return measure(tmp), steps * MP3GAIN_STEP_DB, 0.0
    report("decoding", 0.02)
    audio, _ = audio_io.decode(path)
    layout = audio_io.pcm_layout(path)
    out = audio * 10 ** (v.gain_db / 20)
    tmp.write_bytes(audio_io.build_pcm(path.read_bytes(), layout, audio_io.to_pcm(out, layout)))
    report("measuring", 0.4)
    return measure(tmp), v.gain_db, 0.0


def check_timing(original: Path, new: Path, sample_rate: int) -> None:
    length = TIMING_WINDOW_S * sample_rate
    pairs = [(audio_io.decode(original)[0], audio_io.decode(new)[0])]
    if original.suffix.lower() == ".mp3":
        pairs.append((audio_io.decode_raw(original), audio_io.decode_raw(new)))
    for a, b in pairs:
        start = max(0, min(len(a), len(b)) // 3)  # a busy part of the track, not the intro
        lag = audio_io.offset(a, b, start, length)
        if lag != 0:
            raise MasterzError(f"timing moved by {lag} samples: not written")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def backup_path(path: Path) -> Path:
    """The folder resolved, not the file: a linked track (the demo's) must keep the same backup path once mastering
    has swapped the link for a real file. For a plain file it's the same path as resolving it whole."""
    return backup_dir() / (path.parent.resolve() / path.name).relative_to("/")


SUPPORTED = (".mp3", ".wav", ".aif", ".aiff")


def master_track(path: Path, m: Measurement, v: Verdict, rules: Rules = Rules(), serato_knows: bool = True) -> Result:
    """`serato_knows=False`: a file just added, not in Serato yet; Serato can stay open (it won't rewrite its tag)."""
    if serato_knows and serato_running():
        raise MasterzError("Serato is open: close it first")
    if tags.read_masterz(path):
        raise MasterzError("already mastered by Masterz")
    if not v.touched:
        raise MasterzError("nothing to do")
    if path.suffix.lower() not in SUPPORTED:
        raise audio_io.UnsupportedFile(f"{path.suffix} files are not handled yet")

    tmp = path.with_name(f".{path.name}.masterz-tmp")
    try:
        if v.verdict == TURN_DOWN:
            after, gain, reduction = write_turn_down(path, tmp, m, v)
        else:
            after, gain, reduction = write_bring_up(path, tmp, m, v, rules)

        report("checking timing", 0.75)
        check_timing(path, tmp, m.sample_rate)
        if serato_knows and serato_running():  # opened while this track was made: it stops here, nothing written
            raise MasterzError("stopped: Serato was opened")
        report("writing", 0.95)
        before_frames = tags.frames_snapshot(path)
        info = {"v": VERSION, "mode": v.verdict, "gain": round(gain, 2), "limit": round(reduction, 2),
                "lufs_before": m.lufs, "lufs_after": after.lufs, "date": datetime.now().isoformat(timespec="seconds"),
                **recipe(v.verdict, m.plr < rules.dense_plr, rules)}  # the recipe: see classify.is_stale
        if v.redownload:  # on the re-download list, mastered anyway (owner, 2026-12-19): a redo masters it again too
            info["forced"] = True
            if after.quality != m.quality:  # a 128k re-encoded at 320k: the file no longer says what it was made from
                info["source"] = m.quality
        tags.mark_mastered(tmp, info, after.lufs - m.lufs)
        after_frames = tags.frames_snapshot(tmp)
        changed = {k for k in before_frames if after_frames.get(k) != before_frames[k]}
        if changed - {f"GEOB:{tags.AUTOTAGS}"}:
            raise MasterzError(f"tags changed by mistake: {sorted(changed)}")

        backup = backup_path(path)
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.unlink(missing_ok=True)  # an older backup of this file (a redo, or after an undo): copy2 keeps a read-only mode, which can't be overwritten
        shutil.copy2(path, backup)
        if sha256(backup) != sha256(path):
            raise MasterzError("backup copy differs from the original")
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

    result = Result(str(path), v.verdict, round(gain, 2), round(reduction, 2), m.lufs, after.lufs,
                    m.true_peak, after.true_peak, str(backup), info["date"], after.to_dict() | {"path": str(path)})
    backup_dir().mkdir(parents=True, exist_ok=True)
    with open(log_file(), "a") as f:
        f.write(json.dumps({"action": "master"} | {k: v for k, v in asdict(result).items() if k != "after"}) + "\n")
    return result


def master_one(path: Path, m: Measurement, v: Verdict, rules: Rules, serato_knows: bool = True,
               progress: MutableMapping | None = None) -> tuple[str, Result | str]:
    """For a process pool: ("done", result), ("left-alone", reason) or ("failed", reason). Never raises.
    `progress`: a dict shared with the server, where this track's steps go (`str(path)`: (step, fraction))."""
    try:
        with progress_into(progress, str(path)):
            return "done", master_track(path, m, v, rules, serato_knows)
    except LeftAlone as e:
        return "left-alone", str(e)
    except Exception as e:  # nothing was written for this track
        return "failed", str(e)


def mp3_sample_rate(rate: int) -> int:
    return rate if rate in (44100, 48000) else 44100 if rate % 44100 == 0 else 48000


def encode_once(source: Path, m: Measurement, rules: Rules, tmp: Path) -> tuple[dict | None, str, Measurement | None]:
    """A lossless file written as MP3 320k with its mastering applied first: one encode only (owner, 2026-11-19): a
    download added, or a track made again from its lossless original (`from_lossless`).
    (Masterz mark or None, what was done, the MP3's measurement when it was made). `tmp` gets the MP3, without tags."""
    v = classify(m, rules)
    rate = mp3_sample_rate(m.sample_rate)
    audio, _ = audio_io.decode(source, rate)
    work = tmp.with_name(tmp.name + ".lame")
    if v.redownload or not v.touched:
        tmp.write_bytes(audio_io.encode_mp3(audio, rate, True, work))
        return None, "on the re-download list, not mastered" if v.redownload else f"{m.lufs:.1f} LUFS: nothing to do", None
    if v.verdict == TURN_DOWN:
        gain, reduction = v.gain_db, 0.0
        tmp.write_bytes(audio_io.encode_mp3(audio * 10 ** (gain / 20), rate, True, work))
        after = measure(tmp)
    else:
        ceiling = LIMITER_CEILING_DB
        for _ in range(MAX_TRIES):
            try:
                out, gain, reduction = bring_up_audio(audio, rate, v.gain_db, rules, ceiling)
            except LeftAlone as e:
                tmp.write_bytes(audio_io.encode_mp3(audio, rate, True, work))
                return None, f"left as is: {e}", None
            tmp.write_bytes(audio_io.encode_mp3(out, rate, True, work))
            after = measure(tmp)
            if after.true_peak <= rules.ceiling_dbtp:
                break
            ceiling -= after.true_peak - rules.ceiling_dbtp + CEILING_STEP_DB
        else:
            raise MasterzError(f"true peak {after.true_peak} dBTP stays above {rules.ceiling_dbtp}")
    info = {"v": VERSION, "mode": v.verdict, "gain": round(gain, 2), "limit": round(reduction, 2),
            "lufs_before": m.lufs, "lufs_after": after.lufs, "date": datetime.now().isoformat(timespec="seconds"),
            "from": m.quality, **recipe(v.verdict, m.plr < rules.dense_plr, rules)}  # the recipe: see classify.is_stale
    return info, f"mastered {m.lufs:.1f} → {after.lufs:.1f} LUFS", after


# A lossless original (owner, 2026-12-14): a FLAC (or WAV, ALAC…) download added as MP3 and mastered in one pass is
# kept in the backup folder, beside where an MP3's backup would be ("X.mp3.flac"). Redo and undo make the MP3 again
# from it, in one encode: an MP3 is never encoded twice.

# Since 2026-12-22 the file it was converted from, whatever its format (AAC, Ogg…): nothing else is left of it.
ORIGINAL_SUFFIXES = (".flac", ".wav", ".aif", ".aiff", ".m4a", ".mp4", ".alac", ".aac", ".ogg", ".opus")


def lossless_backup_path(path: Path, suffix: str) -> Path:
    b = backup_path(path)
    return b.with_name(b.name + suffix.lower())


def lossless_backup(path: Path) -> Path | None:
    """The lossless original `path` was made from, if one was kept."""
    for suffix in ORIGINAL_SUFFIXES:
        if (c := lossless_backup_path(path, suffix)).exists():
            return c
    return None


def keep_original(path: Path, original: Path) -> Path:
    """Keep the file an MP3 was just made from (checked byte for byte)."""
    backup = lossless_backup_path(path, original.suffix)
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.unlink(missing_ok=True)
    shutil.copyfile(original, backup)
    if sha256(backup) != sha256(original):
        backup.unlink()
        raise MasterzError("the original's copy differs")
    return backup


def has_original(path: Path) -> bool:
    """Something to undo from or make again from: a backup of the file, or its lossless original."""
    return backup_path(path).exists() or lossless_backup(path) is not None


def from_lossless(path: Path, rules: Rules, mastered: bool, serato_knows: bool = True) -> tuple[dict | None, str, Measurement]:
    """The MP3 made again from its lossless original, one encode: mastered with `rules` (a redo) or not (an undo).
    Its tag is kept byte for byte (cues, play count…), the Masterz mark set or removed, Serato's auto-gain moved by the
    change in loudness; the timing is checked against the current file before it's replaced.
    (Masterz mark or None, what was done, the new file's measurement)."""
    if serato_knows and serato_running():
        raise MasterzError("Serato is open: close it first")
    original = lossless_backup(path)
    if original is None:
        raise MasterzError("no lossless original for this file")
    report("measuring", 0.03)
    now, m = measure(path), measure(original)
    tmp = path.with_name(f".{path.name}.masterz-tmp")
    try:
        report("encoding", 0.1)
        if mastered:
            info, done, after = encode_once(original, m, rules, tmp)
        else:
            rate = mp3_sample_rate(m.sample_rate)
            audio, _ = audio_io.decode(original, rate)
            tmp.write_bytes(audio_io.encode_mp3(audio, rate, True, tmp.with_name(tmp.name + ".lame")))
            info, done, after = None, "original put back", None
        after = after or measure(tmp)
        report("checking timing", 0.75)
        check_timing(path, tmp, now.sample_rate)
        report("writing", 0.95)
        tag = tags.read_tag(path.read_bytes())
        if tag:
            tmp.write_bytes(tags.write_tag(tmp.read_bytes(), tag))
        before_frames = tags.frames_snapshot(path)
        tags.rewrite_tag(tmp, after.lufs - now.lufs, info)
        changed = {k for k, f in before_frames.items() if tags.frames_snapshot(tmp).get(k) != f}
        if changed - {f"GEOB:{tags.AUTOTAGS}"}:
            raise MasterzError(f"tags changed by mistake: {sorted(changed)}")
        if serato_knows and serato_running():  # opened meanwhile: nothing written
            raise MasterzError("stopped: Serato was opened")
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    backup_dir().mkdir(parents=True, exist_ok=True)
    with open(log_file(), "a") as f:
        f.write(json.dumps({"action": "redo-lossless" if mastered else "undo-lossless", "path": str(path),
                            "from": str(original), "mastered": info,
                            "date": datetime.now().isoformat(timespec="seconds")}) + "\n")
    return info, done, replace(after, path=str(path))


def redo_one(path: Path, rules: Rules, serato_knows: bool = True,
             progress: MutableMapping | None = None) -> tuple[str, Result | Measurement | str]:
    """A mastered track the settings no longer suit, made again from its original (owner, 2026-12-07): the original is put
    back from the backup (`undo`), then judged and mastered like any new track. Never raises. Returns
    ("done", result), ("restored", measurement: the original is fine as it is), ("left-alone", reason: the original
    is back, mastering it isn't worth it) or ("failed", reason: nothing changed, or the original is back).
    If mastering fails after the restore, the original stays: a safe state, never a half-done file."""
    try:
        info = tags.read_masterz(path)
        if not info or not is_stale(info, rules):
            return "failed", "its settings haven't changed"
        if not backup_path(path).exists() and lossless_backup(path):
            with progress_into(progress, str(path)):
                info, done, after = from_lossless(path, rules, True, serato_knows)
            if info:
                return "done", Result(str(path), info["mode"], info["gain"], info["limit"], info["lufs_before"],
                                      after.lufs, 0.0, after.true_peak, str(lossless_backup(path)), info["date"],
                                      after.to_dict())
            return ("left-alone", done.removeprefix("left as is: ")) if done.startswith("left as is") else ("restored", after)
        if not backup_path(path).exists():
            return "failed", "no backup of the original to start from"
        with progress_into(progress, str(path)):
            report("restoring the original", 0.02)
            undo(path)
            report("measuring the original", 0.04)
            m = measure(path)
            v = classify(m, rules)
            if (v.redownload and not info.get("forced")) or not v.touched:
                return "restored", m
            try:
                return "done", master_track(path, m, v, rules, serato_knows)
            except LeftAlone as e:
                return "left-alone", str(e)
    except Exception as e:
        return "failed", str(e)


def undo(path: Path) -> None:
    """Put the original file back from the backup."""
    if serato_running():
        raise MasterzError("Serato is open: close it first")
    backup = backup_path(path)
    if not backup.exists() and lossless_backup(path):  # made in one pass from a lossless file: made again, not mastered
        from_lossless(path, Rules(), False)
        return
    if not backup.exists():
        raise MasterzError("no backup for this file")
    tmp = path.with_name(f".{path.name}.masterz-tmp")
    shutil.copy2(backup, tmp)
    if sha256(tmp) != sha256(backup):
        tmp.unlink()
        raise MasterzError("restored copy differs from the backup")
    os.replace(tmp, path)
    with open(log_file(), "a") as f:
        f.write(json.dumps({"action": "undo", "path": str(path), "date": datetime.now().isoformat(timespec="seconds")}) + "\n")
