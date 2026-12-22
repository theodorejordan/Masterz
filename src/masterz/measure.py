"""Measure a track: loudness, peaks, dynamics, real bandwidth. Never changes the file.

One ffmpeg pass decodes the track: its `ebur128` filter measures loudness (ITU-R BS.1770 / EBU R128, true peak
4x oversampled) and the same decoded audio, as 32-bit floats, is read here for what ffmpeg doesn't measure.
"""

import json
import re
import subprocess
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from masterz.audio_io import to_stereo

CHUNK_SECONDS = 1
FFT_SIZE = 8192


@dataclass
class Measurement:
    path: str
    codec: str
    bitrate_kbps: int | None  # average for VBR; None for lossless
    sample_rate: int
    duration_s: float
    lufs: float  # integrated loudness
    lra: float  # loudness range (LU)
    true_peak: float  # dBTP
    sample_peak: float  # dBFS
    overs_per_min: float  # decoded samples above 0 dBFS, per minute (both channels): a clipped master shows many
    cutoff_khz: float  # highest frequency with real content (≈16 for a 128k MP3, ≈20 for a good 320k)

    @property
    def plr(self) -> float:
        """Peak to loudness ratio: how much room the peaks have above the average level. Low = squashed."""
        return self.true_peak - self.lufs

    @property
    def quality(self) -> str:
        """What the file claims to be, e.g. "MP3 320k", "MP3 ~256k VBR", "WAV 16-bit", "FLAC"."""
        return quality_label(self.codec, self.bitrate_kbps)

    def to_dict(self) -> dict:
        return asdict(self) | {"plr": round(self.plr, 2), "quality": self.quality}


CBR_RATES = {32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320}
CODEC_NAMES = {"mp3": "MP3", "aac": "AAC", "alac": "ALAC", "flac": "FLAC"}


def quality_label(codec: str, bitrate_kbps: int | None) -> str:
    if codec.startswith("pcm_"):
        bits = "".join(c for c in codec if c.isdigit())
        return f"WAV/AIFF {bits}-bit" if bits else "WAV/AIFF"
    name = CODEC_NAMES.get(codec, codec.upper())
    if bitrate_kbps is None:
        return name
    if bitrate_kbps in CBR_RATES:
        return f"{name} {bitrate_kbps}k"
    return f"{name} ~{bitrate_kbps}k VBR"


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=codec_name,bit_rate,sample_rate,channels:format=duration,bit_rate", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


SUMMARY_VALUES = {
    "lufs": r"I:\s+(-?[\d.]+|-inf) LUFS",
    "lra": r"LRA:\s+(-?[\d.]+) LU",
    "true_peak": r"True peak:\s+Peak:\s+(-?[\d.]+|-inf) dBFS",
    "sample_peak": r"Sample peak:\s+Peak:\s+(-?[\d.]+|-inf) dBFS",
}


def parse_ebur128_summary(stderr: str) -> dict[str, float]:
    summary = stderr[stderr.rindex("Summary:") :]
    values = {}
    for key, pattern in SUMMARY_VALUES.items():
        match = re.search(pattern, summary)
        if not match:
            raise ValueError(f"no {key} in ffmpeg's ebur128 summary")
        values[key] = float(match.group(1))
    return values


def cutoff_khz(power: np.ndarray, sample_rate: int) -> float:
    """Highest frequency clearly above the spectrum's floor. `power`: mean power spectrum (rfft bins)."""
    db = 10 * np.log10(power + 1e-20)
    freqs = np.linspace(0, sample_rate / 2, len(power))
    smooth = np.convolve(db, np.ones(9) / 9, mode="same")
    floor = np.percentile(smooth[freqs > 5000], 5)
    above = np.nonzero((smooth > floor + 20) & (freqs < sample_rate / 2 - 200))[0]
    return round(freqs[above[-1]] / 1000, 1) if len(above) else 0.0


def measure(path: Path) -> Measurement:
    info = probe(path)
    stream = info["streams"][0]
    sample_rate = int(stream["sample_rate"])
    codec = stream["codec_name"]
    lossless = codec.startswith("pcm") or codec in ("flac", "alac")
    bitrate = stream.get("bit_rate") or info["format"].get("bit_rate")

    proc = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0", "-ac", "2",
         "-af", ",".join(f for f in (to_stereo(stream.get("channels", 2)), "ebur128=peak=true+sample") if f), "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    stderr_lines: list[bytes] = []
    reader = threading.Thread(target=lambda: stderr_lines.extend(proc.stderr))
    reader.start()

    window = np.hanning(FFT_SIZE).astype(np.float32)
    power = np.zeros(FFT_SIZE // 2 + 1)
    frames = 0
    samples = overs = 0
    chunk_bytes = sample_rate * CHUNK_SECONDS * 2 * 4
    while block := proc.stdout.read(chunk_bytes):
        x = np.frombuffer(block[: len(block) // 8 * 8], dtype=np.float32).reshape(-1, 2)
        samples += len(x)
        overs += int(np.sum(np.abs(x) > 1.0))
        if len(x) >= FFT_SIZE:
            mono = x[:FFT_SIZE].mean(axis=1) * window
            power += np.abs(np.fft.rfft(mono)) ** 2
            frames += 1
    proc.wait()
    reader.join()
    stderr = b"".join(stderr_lines).decode("utf-8", "replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed on {path}: {stderr[-500:]}")

    minutes = max(samples / sample_rate / 60, 1e-9)
    loud = parse_ebur128_summary(stderr)
    return Measurement(
        path=str(path),
        codec=codec,
        bitrate_kbps=None if lossless or not bitrate else round(int(bitrate) / 1000),
        sample_rate=sample_rate,
        duration_s=round(samples / sample_rate, 1),
        lufs=loud["lufs"],
        lra=loud["lra"],
        true_peak=loud["true_peak"],
        sample_peak=loud["sample_peak"],
        overs_per_min=round(overs / minutes, 1),
        cutoff_khz=cutoff_khz(power / max(frames, 1), sample_rate),
    )


# The player's waveform (server.py serves it; the demo's are made at build time, demo.py)

EXCERPT_S = 45
WAVE_BUCKETS = 10000  # enough detail to zoom in (about 40 per second on a 4-minute track)
WAVE_RATE = 8000


def waveform(f: Path) -> dict:
    """Peaks (min, max) per bucket on a mono 8 kHz decode, and the start of the busiest 45 s after the intro."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-map", "0:a:0", "-ac", "1", "-ar", str(WAVE_RATE),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)
    duration = len(x) / WAVE_RATE
    n = len(x) // WAVE_BUCKETS * WAVE_BUCKETS
    buckets = x[:n].reshape(WAVE_BUCKETS, -1)
    rms = np.sqrt((buckets.astype(np.float64) ** 2).mean(axis=1))
    width = max(1, round(EXCERPT_S / duration * WAVE_BUCKETS)) if duration else 1
    energy = np.convolve(rms, np.ones(width), mode="valid")  # loudness of each 45 s window
    first = int(WAVE_BUCKETS * 0.2)  # skip the DJ intro
    best = first + int(np.argmax(energy[first:])) if len(energy) > first else 0
    return {"duration": round(duration, 2), "min": np.round(buckets.min(axis=1), 3).tolist(),
           "max": np.round(buckets.max(axis=1), 3).tolist(),
           "suggested_start": round(max(0.0, min(best / WAVE_BUCKETS * duration, duration - EXCERPT_S)), 1),
           "excerpt": EXCERPT_S}
