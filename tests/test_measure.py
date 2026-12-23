import subprocess

import numpy as np
import pytest

from masterz.measure import cutoff_khz, measure, parse_ebur128_summary, quality_label, waveform

SUMMARY = """[Parsed_ebur128_0 @ 0x1] Summary:

  Integrated loudness:
    I:         -10.3 LUFS
    Threshold: -20.5 LUFS

  Loudness range:
    LRA:         3.9 LU
    Threshold: -30.4 LUFS
    LRA low:   -12.3 LUFS
    LRA high:   -8.4 LUFS

  Sample peak:
    Peak:        2.8 dBFS

  True peak:
    Peak:        2.9 dBFS
"""


def test_parse_ebur128_summary():
    assert parse_ebur128_summary("t: 1 M: -9\n" + SUMMARY) == {
        "lufs": -10.3, "lra": 3.9, "true_peak": 2.9, "sample_peak": 2.8}


def test_quality_label():
    assert quality_label("mp3", 320) == "MP3 320k"
    assert quality_label("mp3", 192) == "MP3 192k"
    assert quality_label("mp3", 258) == "MP3 ~258k VBR"
    assert quality_label("pcm_s24le", None) == "WAV/AIFF 24-bit"
    assert quality_label("flac", None) == "FLAC"


def test_cutoff_of_lowpassed_noise():
    rng = np.random.default_rng(0)
    freqs = np.linspace(0, 22050, 4097)
    power = np.where(freqs < 16000, 1.0, 1e-9) * rng.uniform(0.5, 1.5, len(freqs))
    assert cutoff_khz(power, 44100) == pytest.approx(16.0, abs=0.2)


def test_measure_a_real_128k_mp3(tmp_path):
    """A 128k MP3 is flagged by its bitrate and its treble stops around 16-17 kHz (LAME's lowpass)."""
    f = tmp_path / "noise.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=d=20:c=pink:a=0.3", "-ac", "2",
                    "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "128k", str(f)], check=True)
    m = measure(f)
    assert m.quality == "MP3 128k"
    assert 15 < m.cutoff_khz < 18
    assert -30 < m.lufs < -5
    assert m.duration_s == pytest.approx(20, abs=0.2)


# The player's waveform

def tone(path, hz, seconds=8, start=0.0, rate=44100):
    t = np.arange(rate * seconds) / rate
    x = 0.5 * np.sin(2 * np.pi * hz * t) * (t >= start)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-", str(path)],
                   input=x.astype(np.float32).tobytes(), check=True)
    return path


@pytest.mark.parametrize("hz,band", [(60, "low"), (800, "mid"), (5100, "high")])
def test_waveform_puts_each_sound_in_its_band(tmp_path, hz, band):
    w = waveform(tone(tmp_path / "tone.wav", hz))
    level = {b: float(np.median(w[b])) for b in ("low", "mid", "high")}
    assert level.pop(band) == pytest.approx(0.5, abs=0.03)
    assert max(level.values()) < 0.06


def test_waveform_keeps_the_time(tmp_path):
    w = waveform(tone(tmp_path / "late.wav", 60, seconds=60, start=40))
    assert w["duration"] == 60
    assert all(len(w[b]) == 10000 for b in ("low", "mid", "high"))
    heard = next(i for i, v in enumerate(w["low"]) if v > 0.25)
    assert heard / 10000 * 60 == pytest.approx(40, abs=0.05)


def test_waveform_offers_the_busiest_30_seconds(tmp_path):
    w = waveform(tone(tmp_path / "late.wav", 60, seconds=90, start=60))
    assert w["excerpt"] == 30
    assert w["suggested_start"] == pytest.approx(60, abs=0.2)


def test_waveform_of_a_track_shorter_than_the_excerpt(tmp_path):
    w = waveform(tone(tmp_path / "short.wav", 60, seconds=3))
    assert w["suggested_start"] == 0 and len(w["low"]) == 10000


def test_waveform_of_a_damaged_file_fails(tmp_path):
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(b"not audio" * 100)
    with pytest.raises(subprocess.CalledProcessError):
        waveform(bad)
