"""How a new copy of a track lines up with the old one, along the whole track (owner, 2026-11-20).

Serato's cues and beatgrid are times in the old file, so the new audio must sit at the same times everywhere.
`diagnose` measures the offset every few seconds and tells which case it is:
- **shift**: the same offset everywhere (another rip starts a little earlier or later): shifted into place;
- **speed**: an offset growing steadily (same master through another clock, e.g. 0.003%): stretched to match;
- **holes**: an offset jumping a few times by a fraction of a second: a damaged copy that lost a few MP3 blocks
  (Basement Jaxx – Fly Life: 52, 52 and 26 ms missing), or an old file that skipped. Each hole is filled from the
  old file (or the extra bit cut), so the timing matches everywhere;
- anything else (another edit, another song, too many jumps): refused, with why.
Speed, holes and a long missing or extra start are proposed to the owner, never applied without his OK.
"""

from dataclasses import dataclass, field

import numpy as np

WINDOW_S = 6.0  # short enough to see where a jump is, long enough not to lock on the next beat
STEP_S = 3.0
TOLERANCE_MS = 0.5  # offsets this close are the same
MIN_SIMILARITY = 0.5  # same master, other encode: ~0.9; another song: ~0
COARSE_SIMILARITY = 0.3  # wide windows may hold a jump or two: a rough match is enough to start from
MIN_MATCHING = 0.6  # share of the track that must line up at all
MAX_SPEED_DIFF = 0.001  # 0.1%
MAX_HOLES = 5
MAX_HOLE_S = 0.2
MAX_START_S = 2.0  # a longer missing or extra start is proposed, not applied silently
XFADE_MS = 3.0  # splices are blended over this


class TimingError(Exception):
    """The new copy can't be lined up: why, in words."""


def align(old: np.ndarray, new: np.ndarray, center: int, length: int) -> tuple[int, float]:
    """(lag, similarity) around `center`: old[n] ≈ new[n - lag]; similarity 1 = identical, ~0 = unrelated."""
    start = max(0, center - length // 2)
    x = old[start : start + length].mean(axis=1).astype(np.float64)
    y = new[start : start + length].mean(axis=1).astype(np.float64)
    if len(x) == 0 or len(y) == 0:
        return 0, 0.0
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
class Hole:
    at_s: float  # where, on the old file's clock
    ms: float  # > 0: audio missing from the new copy (filled from the old file); < 0: extra in the new copy (cut)


@dataclass
class Piece:
    start: int  # on the old file's clock, in samples
    source: str  # "new" or "old"
    lag: int = 0  # for "new": old[t] ≈ new[t - lag]


@dataclass
class Timing:
    kind: str  # "shift", "speed" or "holes"
    lag: int  # at the start, in samples
    similarity: float
    ratio: float = 1.0  # "speed": the new copy stretched by this much
    holes: list[Hole] = field(default_factory=list)
    pieces: list[Piece] = field(default_factory=list)  # "holes", and a long missing start
    start_s: float = 0.0  # > MAX_START_S: the new copy lacks this much of the start (< 0: has this much more)
    gain: float = 1.0  # new ≈ gain · old (level of the patches)

    @property
    def needs_ok(self) -> bool:
        """A repair the owner accepts first."""
        return self.kind != "shift" or abs(self.start_s) > MAX_START_S


def _measure(old: np.ndarray, new: np.ndarray, sr: int, window_s: float = WINDOW_S, step_s: float = STEP_S):
    """[(center, lag, similarity)] every `step_s`, silent parts skipped."""
    n = min(len(old), len(new))
    length = int(window_s * sr)
    if n < 2 * length:  # a short track: three wide windows
        length = max(n // 3, 1)
        centers = [n // 4, n // 2, 3 * n // 4]
    else:
        centers = list(range(length // 2, n - length // 2, int(step_s * sr)))
    points = []
    for c in centers:
        seg = old[c - length // 2 : c + length // 2]
        if len(seg) == 0 or float(np.sqrt((seg**2).mean())) < 1e-3:
            continue
        lag, sim = align(old, new, c, length)
        points.append((c, lag, sim))
    return points, length


def _gain(old: np.ndarray, new: np.ndarray, lag: int, center: int, length: int) -> float:
    o = old[center - length // 2 : center + length // 2].mean(axis=1).astype(np.float64)
    s = center - length // 2 - lag
    if s < 0:
        return 1.0
    w = new[s : s + len(o)].mean(axis=1).astype(np.float64)
    if len(w) != len(o) or not np.dot(o, o):
        return 1.0
    return float(np.clip(np.dot(o, w) / np.dot(o, o), 0.25, 4.0))


def _locate(old, new, lag1: int, lag2: int, lo: int, hi: int, gain: float, sr: int) -> int:
    """Where the offset changes from lag1 to lag2, between lo and hi (old clock): the split that best explains
    both sides. Missing audio (lag2 > lag1) leaves a gap [p, p + d) that neither side covers."""
    d = lag2 - lag1
    lo = max(lo, lag1, lag2, 0)
    hi = min(hi, len(old) - max(d, 0), len(new) + min(lag1, lag2))
    if hi - lo < 2:
        return lo
    t = np.arange(lo, hi + max(d, 0))
    o = old[t].mean(axis=1) * gain
    box = np.ones(max(1, int(0.005 * sr))) / max(1, int(0.005 * sr))
    r1 = np.convolve(np.abs(o - new[np.clip(t - lag1, 0, len(new) - 1)].mean(axis=1)), box, "same")
    r2 = np.convolve(np.abs(o - new[np.clip(t - lag2, 0, len(new) - 1)].mean(axis=1)), box, "same")
    c1 = np.concatenate([[0.0], np.cumsum(r1)])
    c2 = np.concatenate([[0.0], np.cumsum(r2)])
    p = np.arange(0, hi - lo)  # split candidates, relative
    after = p + max(d, 0)
    cost = c1[p] + (c2[-1] - c2[after])
    return lo + int(np.argmin(cost))


def diagnose(old: np.ndarray, new: np.ndarray, sr: int) -> Timing:
    """How `new` lines up with `old` along the track, or TimingError saying why it can't."""
    tol = max(1, round(sr * TOLERANCE_MS / 1000))
    # A first, coarse offset (wide windows), so the fine ones only look for what's left
    n = min(len(old), len(new))
    wide = min(20 * sr, max(n // 3, 1))
    coarse = [align(old, new, int(n * p), wide) for p in (0.2, 0.35, 0.5, 0.65, 0.8)]
    if max(sim for _, sim in coarse) < COARSE_SIMILARITY:
        raise TimingError("it doesn't sound like the same recording: another song, version or master")
    base = max(coarse, key=lambda c: c[1])[0]  # the clearest match (a window with a jump may lock on a beat)
    moved = shift(new, base)

    points, length = _measure(old, moved, sr)
    if not points:
        raise TimingError("the old track is silent where it's compared")
    good = [(c, lag + base, s) for c, lag, s in points if s >= MIN_SIMILARITY]
    if len(good) < MIN_MATCHING * len(points):
        share = len(good) / len(points)
        raise TimingError(f"only {share:.0%} of the track matches the old one: another edit or version")
    similarity = float(np.median([s for _, _, s in good]))
    lags = np.array([lag for _, lag, _ in good])
    centers = np.array([c for c, _, _ in good], float)
    start_s = lags[0] / sr if len(lags) else 0.0

    if lags.max() - lags.min() <= tol:
        lag = int(np.median(lags))
        return Timing("shift", lag, similarity, start_s=lag / sr)

    if len(good) >= 3:
        slope, intercept = np.polyfit(centers, lags.astype(float), 1)
        residual = np.abs(lags - (slope * centers + intercept)).max()
        if residual <= 2 * tol and 0 < abs(slope) < MAX_SPEED_DIFF:
            return Timing("speed", int(round(intercept)), similarity, ratio=float(1 / (1 - slope)), start_s=start_s)

    # Steps: runs of the same offset; a lone point between two runs straddles a jump, it's left out
    runs: list[list] = []
    for c, lag, _ in good:
        if runs and abs(lag - runs[-1][1]) <= tol:
            runs[-1][2] = c
            runs[-1][3] += 1
        else:
            runs.append([c, lag, c, 1])  # first center, lag, last center, count
    steady = sum(r[3] for r in runs if r[3] > 1)
    if steady < 0.7 * len(good):  # the offset keeps moving: not a few holes (windows over a jump do move)
        lo, hi = np.percentile(lags, [10, 90])  # a window straddling a jump can lock on a beat: left out
        spread = (hi - lo) / sr * 1000
        raise TimingError(f"the timing drifts by {spread:.0f} ms along the track, unevenly or too fast to match: "
                          f"another speed or edit")
    runs = [r for i, r in enumerate(runs) if r[3] > 1 or i in (0, len(runs) - 1)]
    merged: list[list] = []
    for r in runs:
        if merged and abs(r[1] - merged[-1][1]) <= tol:
            merged[-1][2], merged[-1][3] = r[2], merged[-1][3] + r[3]
        else:
            merged.append(r)
    jumps = [(a, b) for a, b in zip(merged, merged[1:])]
    if not jumps:
        lag = int(np.median(lags))
        return Timing("shift", lag, similarity, start_s=lag / sr)
    sizes = [abs(b[1] - a[1]) / sr for a, b in jumps]
    if len(jumps) > MAX_HOLES or max(sizes) > MAX_HOLE_S:
        where = ", ".join(f"{a[2] / sr // 60:.0f}:{a[2] / sr % 60:02.0f}" for a, _ in jumps[:6])
        raise TimingError(f"the timing jumps {len(jumps)} times along the track (near {where}), by up to "
                          f"{max(sizes) * 1000:.0f} ms: another edit, or a badly damaged copy")

    gain = _gain(old, new, merged[0][1], int(merged[0][0]), length)
    pieces = [Piece(0, "new", merged[0][1])]
    holes = []
    for a, b in jumps:
        lo, hi = int(a[2]) - length // 2, int(b[0]) + length // 2
        p = _locate(old, new, a[1], b[1], lo, hi, gain, sr)
        d = b[1] - a[1]
        if d > 0:  # missing from the new copy: the old file's audio fills it
            pieces += [Piece(p, "old"), Piece(p + d, "new", b[1])]
        else:  # extra in the new copy: skipped
            pieces.append(Piece(p, "new", b[1]))
        holes.append(Hole(round(p / sr, 2), round(d / sr * 1000, 1)))
    return Timing("holes", merged[0][1], similarity, holes=holes, pieces=pieces, start_s=start_s, gain=gain)


def _piece_audio(piece: Piece, old: np.ndarray, new: np.ndarray, t0: int, t1: int, gain: float) -> np.ndarray:
    """A piece's samples on [t0, t1) of the old clock (zeros where it has none)."""
    out = np.zeros((t1 - t0, 2), np.float32)
    src, offset = (old, 0) if piece.source == "old" else (new, piece.lag)
    a, b = max(t0 - offset, 0), min(t1 - offset, len(src))
    if b > a:
        out[a + offset - t0 : b + offset - t0] = src[a:b] * (gain if piece.source == "old" else 1.0)
    return out


def render(old: np.ndarray, new: np.ndarray, timing: Timing, sr: int) -> np.ndarray:
    """The new audio on the old file's clock: pieces of the new copy, holes filled from the old file, splices
    blended over a few ms. A long missing start is filled from the old file too."""
    pieces = list(timing.pieces) or [Piece(0, "new", timing.lag)]
    if timing.start_s > MAX_START_S and pieces[0].source == "new":  # the new copy lacks the start: the old one's
        first = pieces[0]
        pieces = [Piece(0, "old"), Piece(first.lag, "new", first.lag)] + pieces[1:]
    last = pieces[-1]
    end = len(new) + last.lag if last.source == "new" else len(old)
    out = np.zeros((max(end, 0), 2), np.float32)
    bounds = [p.start for p in pieces[1:]] + [end]
    for piece, stop in zip(pieces, bounds):
        if stop > piece.start:
            out[piece.start : stop] = _piece_audio(piece, old, new, piece.start, stop, timing.gain)
    xf = max(1, int(XFADE_MS / 1000 * sr))
    ramp = np.linspace(0, 1, 2 * xf, dtype=np.float32)[:, None]
    for a, b in zip(pieces, pieces[1:]):
        t0, t1 = max(b.start - xf, 0), min(b.start + xf, len(out))
        if t1 - t0 == 2 * xf:
            out[t0:t1] = _piece_audio(a, old, new, t0, t1, timing.gain) * (1 - ramp) + \
                _piece_audio(b, old, new, t0, t1, timing.gain) * ramp
    return out
