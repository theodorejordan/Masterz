"""Transparent true-peak limiter. Works on the whole track at once, so its lookahead adds no delay.

How it works, per sample:
1. find the true peak (the waveform between samples, 4x oversampled), then the gain that keeps it under the ceiling;
2. lookahead: the gain starts going down `lookahead_ms` before a peak and reaches the needed value on time
   (a minimum over a window, then a smooth average), so a peak is never clipped and the dip is smooth;
3. release: after the peak, the gain comes back to 1 over `release_ms`.
The gain never goes above 1: quiet parts are never touched, only the peaks above the ceiling are turned down.
"""

import numpy as np
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import resample_poly

OVERSAMPLE = 4
CHUNK = 1 << 18  # samples per oversampling chunk (memory stays small on long tracks)
MARGIN = 256  # extra samples on each side of a chunk, so the oversampling filter has context
RELEASE_BLOCK = 32


def db(x: float) -> float:
    return 20 * np.log10(max(x, 1e-12))


def true_peak_envelope(x: np.ndarray) -> np.ndarray:
    """Per sample, the highest absolute value of the 4x oversampled waveform around it, all channels."""
    n = len(x)
    env = np.empty(n, np.float32)
    for start in range(0, n, CHUNK):
        lo, hi = max(0, start - MARGIN), min(n, start + CHUNK + MARGIN)
        up = np.abs(resample_poly(x[lo:hi], OVERSAMPLE, 1, axis=0)).max(axis=1)
        per_sample = up[: (hi - lo) * OVERSAMPLE].reshape(-1, OVERSAMPLE).max(axis=1)
        per_sample = np.maximum(per_sample, np.abs(x[lo:hi]).max(axis=1))
        env[start : min(n, start + CHUNK)] = per_sample[start - lo : start - lo + min(CHUNK, n - start)]
    return env


def true_peak_db(x: np.ndarray) -> float:
    return db(float(true_peak_envelope(x).max())) if len(x) else -np.inf


def gain_curve(peaks: np.ndarray, ceiling: float, sample_rate: int,
               lookahead_ms: float = 2.0, release_ms: float = 100.0) -> np.ndarray:
    needed = np.minimum(1.0, ceiling / np.maximum(peaks, 1e-12)).astype(np.float32)
    if needed.min() >= 1.0:
        return needed
    look = max(1, round(lookahead_ms * sample_rate / 1000))
    held = minimum_filter1d(needed, size=2 * look + 1, mode="nearest")  # covers [n - look, n + look]
    smooth = uniform_filter1d(held, size=look + 1, mode="nearest")  # each averaged value already ≤ needed[n]
    smooth = np.minimum(smooth, needed)  # guard against float rounding

    # Release, on blocks of 32 samples: drop at once, come back exponentially.
    n = len(smooth)
    pad = (-n) % RELEASE_BLOCK
    blocks = np.concatenate([smooth, np.ones(pad, np.float32)]).reshape(-1, RELEASE_BLOCK).min(axis=1)
    coef = 1 - np.exp(-RELEASE_BLOCK / (release_ms / 1000 * sample_rate))
    env = np.empty_like(blocks)
    level = 1.0
    for i, b in enumerate(blocks):
        level = b if b < level else level + (1 - level) * coef
        env[i] = level
    centres = np.arange(len(blocks)) * RELEASE_BLOCK + RELEASE_BLOCK / 2
    released = np.interp(np.arange(n), centres, env).astype(np.float32)
    return np.minimum(smooth, released)


def limit(x: np.ndarray, sample_rate: int, ceiling_db: float, peaks: np.ndarray | None = None,
          **kwargs) -> tuple[np.ndarray, float]:
    """(limited audio, deepest gain reduction in dB). `x`: float array (samples, channels).
    `peaks`: its true-peak envelope if already known (the envelope of x * g is g times the envelope of x)."""
    ceiling = 10 ** (ceiling_db / 20)
    g = gain_curve(true_peak_envelope(x) if peaks is None else peaks, ceiling, sample_rate, **kwargs)
    return (x * g[:, None]).astype(np.float32), -db(float(g.min()))
