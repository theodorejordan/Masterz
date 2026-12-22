"""Replace a track's audio by a better copy, keeping everything Serato knows about it (owner, 2026-11-13).

Serato links cues, loops, beatgrid, play count and crates to the file's path and to its tag, so the new audio is
written at the old path, under the old tag, and must line up in time with the old audio (or cues would move):
1. `check`: the new copy is the same track (its audio matches the old one at 3 points of the track, with the same
   offset everywhere) and how far it is offset. Nothing is written.
2. `replace_track`: within 1 ms in both MP3 decoding modes, the new MP3's frames are kept as they are (no re-encode);
   otherwise the audio is shifted by the offset and encoded once (320k, the old file's gapless convention).
   Then the same checks as mastering: timing, tag frames. The old file goes to `~/Masterz Backup/Replaced/<path>`.
3. `undo_step`: one step back per call: mastering of the new copy first, then the replacement itself.

A WAV or AIFF stays one (owner, 2026-12-22): the new copy, whatever its format, is decoded and written as real WAV/AIFF
samples at the old path, in the old file's bit depth and sample rate. Never an MP3 under a .wav name: players pick
the decoder from the extension.
"""

import json
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from masterz import audio_io, tags, timing
from masterz import master as mastering
from masterz.classify import Rules, classify
from masterz.measure import Measurement, measure

TOLERANCE_MS = 1.0  # Serato stores cues in ms: under 1 ms, nothing moves
MAX_SHIFT_S = 2.0  # further than that, it's probably another edit of the track
MIN_SIMILARITY = 0.5  # same master, other encode: ~0.95; another song: ~0
MAX_SPREAD_MS = 0.5  # the offset must be the same along the track, or the speed differs
WINDOW_S = 20
POINTS = (0.2, 0.35, 0.5, 0.65, 0.8)
MAX_SPEED_DIFF = 0.001  # a steady drift under 0.1% is the same master at a slightly other speed (another clock):
# the new copy is stretched to match (0.003% on Drifters Inc. – Rubberfunk ≈ 0.05 cent of pitch, inaudible). Owner, 2026-11-19
REPLACEABLE = (".mp3", ".wav", ".aif", ".aiff")


class ReplaceError(mastering.MasterzError):
    pass


class SpeedDiffers(ReplaceError):
    """The offset grows steadily along the track: the new copy runs `ratio` times as fast as the old one."""

    def __init__(self, message: str, ratio: float):
        super().__init__(message)
        self.ratio = ratio


def match_speed(audio: np.ndarray, ratio: float) -> np.ndarray:
    """The audio slowed down (ratio > 1) or sped up so it lasts as long as the old one: high-quality resampling."""
    from fractions import Fraction

    from scipy.signal import resample_poly

    f = Fraction(ratio).limit_denominator(200_000)
    if f == 1:
        return audio
    return resample_poly(audio, f.numerator, f.denominator, axis=0).astype(np.float32)


def replaced_path(path: Path) -> Path:
    """Where the old file is kept: `~/Masterz Backup/Replaced/<same path>`, never overwritten."""
    return mastering.backup_dir() / "Replaced" / (path.parent.resolve() / path.name).relative_to("/")  # as backup_path


def incoming_dir() -> Path:
    """Dropped files waiting to be checked and applied."""
    return mastering.backup_dir() / "incoming"


def align(old: np.ndarray, new: np.ndarray, center: int, length: int) -> tuple[int, float]:
    """(lag, similarity) around `center`: old[n] ≈ new[n - lag], similarity 1 = identical, ~0 = unrelated.
    A positive lag means the new copy starts early: it needs `lag` samples of silence in front."""
    start = max(0, center - length // 2)
    x = old[start : start + length].mean(axis=1).astype(np.float64)
    y = new[start : start + length].mean(axis=1).astype(np.float64)
    n = len(x) + len(y)
    corr = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(y, n)), n)
    k = int(np.argmax(corr))
    norm = float(np.sqrt(np.dot(x, x) * np.dot(y, y))) or 1.0
    return (k if k < n // 2 else k - n), float(corr[k] / norm)


def shift(audio: np.ndarray, lag: int) -> np.ndarray:
    if lag > 0:
        return np.concatenate([np.zeros((lag, audio.shape[1]), audio.dtype), audio])
    return audio[-lag:]


@dataclass
class Check:
    ok: bool
    problem: str | None = None
    lag_samples: int = 0  # how much the new copy is shifted to line up (positive: later)
    lag_ms: float = 0.0
    similarity: float = 0.0
    lossless: bool = False  # the new MP3's frames are kept as they are
    speed_ratio: float = 1.0  # the new copy stretched by this much to run exactly like the old one (1: as it is)
    timing: str = ""  # "shift", "speed" or "holes" (timing.py)
    holes: list[dict] = field(default_factory=list)  # [{at_s, ms}]: > 0 missing in the new copy, < 0 extra in it
    start_s: float = 0.0  # how much later the new copy starts (< 0: earlier)
    needs_ok: bool = False  # a repair the owner accepts first (speed, holes, a long start)
    old_duration_s: float = 0.0
    new_duration_s: float = 0.0
    new: dict = field(default_factory=dict)  # the new copy's measurement
    quality: str = ""
    flags: list[str] = field(default_factory=list)
    redownload: bool = False
    verdict: str = ""  # what mastering will do with the new copy (classify)
    gain_db: float = 0.0


def _codec(path: Path) -> tuple[str, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                          "stream=codec_name,sample_rate", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    parts = out.stdout.strip().split(",")
    if out.returncode != 0 or len(parts) < 2:
        raise ReplaceError("not an audio file")
    return parts[0], int(parts[1])


def line_up(old: np.ndarray, new: np.ndarray, sample_rate: int) -> tuple[int, float]:
    """(lag, similarity) of the new audio against the old, or ReplaceError saying why it doesn't line up."""
    n = min(len(old), len(new))
    length = min(WINDOW_S * sample_rate, n // 3)
    found = []
    for p in POINTS:
        center = int(n * p)
        seg = old[center - length // 2 : center + length // 2]
        if len(seg) == 0 or float(np.sqrt((seg**2).mean())) < 1e-3:  # silence tells nothing
            continue
        found.append((*align(old, new, center, length), center))
    if not found:
        raise ReplaceError("the old track is silent where it's compared")
    similarity = min(s for _, s, _ in found)
    if similarity < MIN_SIMILARITY:
        raise ReplaceError(f"doesn't match the old track ({similarity:.0%} alike): another song, or another speed")
    lags = [lag for lag, _, _ in found]
    spread_ms = (max(lags) - min(lags)) / sample_rate * 1000
    if spread_ms > MAX_SPREAD_MS:
        # A straight line (same speed everywhere, only slightly different) can be matched; anything else can't
        centers = np.array([c for _, _, c in found], float)
        slope, intercept = np.polyfit(centers, np.array(lags, float), 1) if len(found) >= 3 else (0.0, 0.0)
        residual_ms = float(np.abs(np.array(lags) - (slope * centers + intercept)).max()) / sample_rate * 1000
        if len(found) >= 3 and residual_ms <= MAX_SPREAD_MS and 0 < abs(slope) < MAX_SPEED_DIFF:
            # old[n] ≈ new[n - lag(n)], lag growing by `slope` per sample: new runs 1/(1 - slope) as fast
            raise SpeedDiffers(f"runs {abs(slope):.4%} {'slower' if slope < 0 else 'faster'}", float(1 / (1 - slope)))
        raise ReplaceError(f"the timing drifts by {spread_ms:.0f} ms along the track: different speed or edit")
    lag = sorted(lags)[len(lags) // 2]
    if abs(lag) > MAX_SHIFT_S * sample_rate:
        raise ReplaceError(f"starts {abs(lag) / sample_rate:.1f} s {'earlier' if lag > 0 else 'later'} than the "
                           f"old one: probably another edit")
    return lag, similarity


def analyse(old: Path, new: Path, old_m: Measurement, rules: Rules = Rules()):
    """(Check, the timing found, old audio, new audio on the old file's clock or None). Reads only."""
    if old.suffix.lower() not in REPLACEABLE:
        return Check(False, f"{old.suffix} tracks can't be replaced yet (MP3, WAV and AIFF only)"), None, None, None
    try:  # its quality first: shown even when it can't replace the old file
        m = measure(new)
    except Exception:
        return Check(False, "the file can't be decoded"), None, None, None
    v = classify(m, rules)
    known = dict(old_duration_s=old_m.duration_s, new_duration_s=m.duration_s, new=m.to_dict(), quality=m.quality,
                 flags=v.flags, redownload=v.redownload, verdict=v.verdict, gain_db=v.gain_db)
    try:
        codec, new_rate = _codec(new)
        old_audio, sample_rate = audio_io.decode(old)
        new_audio, _ = audio_io.decode(new, sample_rate)
        t = timing.diagnose(old_audio, new_audio, sample_rate)
        if t.kind == "speed":  # stretched, then the offset left is measured again
            stretched = match_speed(new_audio, t.ratio)
            after = timing.diagnose(old_audio, stretched, sample_rate)
            if after.kind != "shift":
                raise ReplaceError("its speed differs and can't be matched exactly")
            ratio, t = t.ratio, timing.Timing("speed", after.lag, after.similarity, ratio=t.ratio, start_s=after.start_s)
            out = timing.render(old_audio, stretched, timing.Timing("shift", t.lag, t.similarity, start_s=t.start_s),
                                sample_rate)
        else:
            ratio = 1.0
            out = None if (t.kind == "shift" and abs(t.lag) <= 1) else timing.render(old_audio, new_audio, t, sample_rate)
        tolerance = round(sample_rate * TOLERANCE_MS / 1000)
        is_mp3 = old.suffix.lower() == ".mp3"
        lossless = is_mp3 and t.kind == "shift" and codec == "mp3" and new_rate == sample_rate and abs(t.lag) <= tolerance
        if lossless:  # players that ignore the gapless info must hear the same timing too
            old_raw, new_raw = audio_io.decode_raw(old), audio_io.decode_raw(new)
            raw_lag, _ = align(old_raw, new_raw, min(len(old_raw), len(new_raw)) // 2,
                               min(WINDOW_S * sample_rate, len(old_raw) // 3))
            lossless = abs(raw_lag) <= tolerance
        if not lossless:
            if is_mp3:
                audio_io.prepare_mp3(old_audio[:1], audio_io.mp3_layout(old))  # an MP3 timing we can't rebuild
            else:
                audio_io.pcm_layout(old)  # a WAV or AIFF variant we can't write
            if out is None:
                out = timing.render(old_audio, new_audio, t, sample_rate)
    except (ReplaceError, timing.TimingError, audio_io.UnsupportedFile) as e:
        return Check(False, str(e), **known), None, None, None
    except subprocess.CalledProcessError:
        return Check(False, "the file can't be decoded", **known), None, None, None
    c = Check(True, None, 0 if lossless else t.lag, round(t.lag / sample_rate * 1000, 1), round(t.similarity, 3),
              lossless, ratio, t.kind, [asdict(h) for h in t.holes], round(t.start_s, 3), t.needs_ok, **known)
    return c, t, old_audio, out


def check(old: Path, new: Path, old_m: Measurement, rules: Rules = Rules()) -> Check:
    """Is `new` the same track as `old`, how does it line up, what's wrong with it and can it be repaired? Reads only."""
    return analyse(old, new, old_m, rules)[0]


def _mp3_frames(data: bytes) -> bytes:
    """The audio frames of an MP3 file, without its ID3v2 and ID3v1 tags."""
    end = len(data) - (128 if data[-128:-125] == b"TAG" else 0)
    return data[audio_io.id3v2_size(data) : end]


def _pcm_file(old: Path, audio: np.ndarray) -> bytes:
    """The old WAV or AIFF with this audio in it, everything else kept. An MP3 can decode past full scale, which whole
    numbers can't hold: it's lowered just enough not to be cut (mastering sets its level next)."""
    layout = audio_io.pcm_layout(old)
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if peak >= 1.0 and not layout.float:
        audio = audio * np.float32(0.999 / peak)
    return audio_io.rebuild_pcm(old.read_bytes(), layout, audio_io.to_pcm(audio, layout))


def _verify_timing(old: Path, new: Path, sample_rate: int) -> None:
    """Every few seconds along the track, in both MP3 decoding modes: the same timing as the old file."""
    tolerance = round(sample_rate * TOLERANCE_MS / 1000)
    pairs = [(audio_io.decode(old)[0], audio_io.decode(new)[0])]
    if old.suffix.lower() == ".mp3":
        pairs.append((audio_io.decode_raw(old), audio_io.decode_raw(new)))
    for a, b in pairs:
        try:
            t = timing.diagnose(a, b, sample_rate)
        except timing.TimingError as e:
            raise ReplaceError(f"after writing, {e}: not written") from None
        if t.kind != "shift" or abs(t.lag) > tolerance:
            raise ReplaceError(f"after writing, the timing is off ({t.kind}, {t.lag} samples): not written")


@dataclass
class Replaced:
    path: str
    lossless: bool
    lag_ms: float
    lufs_before: float
    lufs_after: float
    backup: str
    date: str
    after: dict  # the new file's measurement, for the cache


def replace_track(path: Path, new: Path, old_m: Measurement, rules: Rules = Rules(), repair: bool = False) -> Replaced:
    """`repair`: the owner accepted the repair the check proposed (speed matched, holes filled, start filled)."""
    if mastering.serato_running():
        raise ReplaceError("Serato is open: close it first")
    c, _, _, lined_up = analyse(path, new, old_m, rules)
    if not c.ok:
        raise ReplaceError(c.problem)
    if c.needs_ok and not repair:
        raise ReplaceError("this copy needs a repair: accept it first")

    tmp = path.with_name(f".{path.name}.masterz-tmp")
    try:
        if path.suffix.lower() != ".mp3":
            tmp.write_bytes(_pcm_file(path, lined_up))  # the old tag chunk stays in it
        else:
            layout = audio_io.mp3_layout(path)
            if c.lossless:
                frames = _mp3_frames(new.read_bytes())
            else:  # on the old file's clock already: shifted, stretched or repaired
                to_encode, header = audio_io.prepare_mp3(lined_up, layout)
                frames = audio_io.encode_mp3(to_encode, old_m.sample_rate, header, tmp)
            tmp.write_bytes(audio_io.build_mp3(frames, layout))  # the old tag, byte for byte
        after = measure(tmp)
        # The old Masterz mark goes (this audio isn't mastered); Serato's auto-gain follows the loudness change.
        tags.rewrite_tag(tmp, after.lufs - old_m.lufs, None)

        _verify_timing(path, tmp, old_m.sample_rate)
        before_frames = tags.frames_snapshot(path)
        after_frames = tags.frames_snapshot(tmp)
        changed = {k for k in before_frames if after_frames.get(k) != before_frames[k]}
        if changed - {f"GEOB:{tags.AUTOTAGS}"}:
            raise ReplaceError(f"tags changed by mistake: {sorted(changed)}")

        # The old file: before any mastering (the mastering backup) if there was one. The first old file stays.
        mastered_backup = mastering.backup_path(path)
        oldest = mastered_backup if mastered_backup.exists() else path
        backup = replaced_path(path)
        if not backup.exists():
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(oldest, backup)
            if mastering.sha256(backup) != mastering.sha256(oldest):
                backup.unlink()
                raise ReplaceError("backup copy differs from the old file")
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
        mastered_backup.unlink(missing_ok=True)  # it was the old audio's: the new copy gets its own when mastered
    finally:
        tmp.unlink(missing_ok=True)

    result = Replaced(str(path), c.lossless, c.lag_ms, old_m.lufs, after.lufs, str(backup),
                      datetime.now().isoformat(timespec="seconds"), after.to_dict() | {"path": str(path)})
    with open(mastering.LOG_FILE, "a") as f:
        f.write(json.dumps({"action": "replace"} | {k: v for k, v in asdict(result).items() if k != "after"}) + "\n")
    return result


def undo_step(path: Path) -> str:
    """One step back: the mastering of the new copy, then the replacement. What was undone, in words."""
    if mastering.serato_running():
        raise mastering.MasterzError("Serato is open: close it first")
    backup = replaced_path(path)
    if mastering.has_original(path) and (tags.read_masterz(path) or not backup.exists()):
        mastering.undo(path)
        return "original restored" if not backup.exists() else "new copy restored, not mastered"
    if not backup.exists():
        raise mastering.MasterzError("no backup for this file")
    tmp = path.with_name(f".{path.name}.masterz-tmp")
    shutil.copy2(backup, tmp)
    if mastering.sha256(tmp) != mastering.sha256(backup):
        tmp.unlink()
        raise mastering.MasterzError("restored copy differs from the backup")
    os.replace(tmp, path)
    backup.unlink()
    mastering.backup_path(path).unlink(missing_ok=True)  # the new copy's: no longer this track's audio
    with open(mastering.LOG_FILE, "a") as f:
        f.write(json.dumps({"action": "undo-replace", "path": str(path),
                            "date": datetime.now().isoformat(timespec="seconds")}) + "\n")
    return "old file put back"
