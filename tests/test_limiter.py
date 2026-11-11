import numpy as np

from masterz.limiter import limit, true_peak_db

SR = 44100


def kicks(seconds=4, level=1.0, seed=0):
    """Short loud bursts over quiet noise: like a kick drum over a mix."""
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 0.05, (SR * seconds, 2))
    for t in range(0, len(x) - 4000, SR // 2):
        x[t : t + 4000] += np.sin(np.arange(4000) * 2 * np.pi * 60 / SR)[:, None] * np.exp(-np.arange(4000) / 1500)[:, None] * level
    return x.astype(np.float32)


def test_peaks_stay_under_the_ceiling():
    x = kicks(level=2.0)
    y, reduction = limit(x, SR, -1.0)
    assert true_peak_db(y) <= -1.0 + 0.05
    assert reduction > 6


def test_below_the_ceiling_nothing_changes():
    x = kicks(level=0.3)
    y, reduction = limit(x, SR, -1.0)
    assert reduction == 0 and np.array_equal(x, y)


def test_gain_comes_back_after_a_peak():
    x = kicks(seconds=2, level=0.0)
    x[1000:1100] = 2.0  # one loud click
    y, _ = limit(x, SR, -1.0)
    before, after = slice(0, 800), slice(SR, 2 * SR)  # before the lookahead (~3.4 ms); 1 s later
    assert np.array_equal(x[before], y[before])
    assert np.allclose(x[after], y[after], rtol=1e-3)


def test_no_delay():
    x = kicks(level=2.0)
    y, _ = limit(x, SR, -1.0)
    corr = [float(np.dot(x[1000:-1000, 0], np.roll(y[:, 0], k)[1000:-1000])) for k in range(-5, 6)]
    assert int(np.argmax(corr)) - 5 == 0
