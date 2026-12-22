"""Read and write audio so the new file lines up with the old one to the sample (cues must not move).

MP3 timing: an MP3 starts with a few silent samples added by the encoder. Some files say how many in a LAME/Info
header ("gapless" info) and players that read it skip them; players that don't read it play them. LAME always adds
576 + 529 = 1105 samples (measured: tests/test_audio_io.py). So:
- source with the header saying 576 (LAME and ffmpeg encoders: most files): decode with the skip, encode with LAME
  and its header. Both kinds of players see the same timing as before.
- source without the header: nobody skips anything. Drop the first 1105 decoded samples and encode without the
  header: LAME's 1105 silent samples take their place, so the timing is the same for everyone.
- any other value: not handled (`UnsupportedFile`).
The ID3 tag (Serato's cues, beatgrid, play count…) is copied byte for byte from the source.

WAV and AIFF: same sample count and format, so only the bytes of the audio chunk are replaced; every other chunk
(Serato's ID3 chunk included) stays as it was.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

LAME_DELAY = 576
LAME_TOTAL_DELAY = 1105  # encoder delay 576 + decoder delay 529


class UnsupportedFile(Exception):
    pass


@dataclass
class Mp3Layout:
    id3v2: bytes  # the whole ID3v2 tag at the start (b"" if none)
    id3v1: bytes  # the 128-byte ID3v1 tag at the end (b"" if none)
    delay: int | None  # encoder delay from the LAME/Info header, None when there is no such header


def id3v2_size(data: bytes) -> int:
    if data[:3] != b"ID3":
        return 0
    size = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
    footer = 10 if data[5] & 0x10 else 0
    return 10 + size + footer


def mp3_layout(path: Path) -> Mp3Layout:
    data = path.read_bytes()
    start = id3v2_size(data)
    first_frame = data[start : start + 2000]
    delay = None
    for marker in (b"Xing", b"Info"):
        k = first_frame.find(marker)
        if k < 0:
            continue
        flags = first_frame[k + 7]  # which optional fields follow: frames, bytes, table of contents, quality
        lame = k + 8 + 4 * bool(flags & 1) + 4 * bool(flags & 2) + 100 * bool(flags & 4) + 4 * bool(flags & 8)
        if first_frame[lame : lame + 4] in (b"LAME", b"Lavc", b"Lavf", b"L3.9"):
            b = first_frame[lame + 21 : lame + 24]
            delay = (b[0] << 4) | (b[1] >> 4)
    id3v1 = data[-128:] if data[-128:-125] == b"TAG" else b""
    return Mp3Layout(data[:start], id3v1, delay)


def to_stereo(channels: int) -> str | None:
    """The ffmpeg filter that plays a mono file on both sides at its own level, as a DJ mixer does; None for the others.
    ffmpeg's own `-ac 2` lowers it by 3 dB: its peaks would read 3 dB under what's in the file."""
    return "pan=stereo|c0=c0|c1=c0" if channels == 1 else None


def _stereo_args(channels: int) -> list[str]:
    f = to_stereo(channels)
    return ["-af", f] if f else ["-ac", "2"]


def _stream(path: Path) -> tuple[int, int]:
    """(sample rate, channels)"""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate,channels",
         "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip().split(",")
    return int(out[0]), int(out[1])


def decode(path: Path, sample_rate: int | None = None) -> tuple[np.ndarray, int]:
    """(float32 audio (samples, 2), sample rate), as players that read gapless info hear it.
    `sample_rate`: resample to it (to compare a file with another one at another rate)."""
    own_rate, channels = _stream(path)
    if channels > 2:
        raise UnsupportedFile(f"{channels} channels")
    resample = ["-ar", str(sample_rate)] if sample_rate and sample_rate != own_rate else []
    sample_rate = sample_rate or own_rate
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", *_stereo_args(channels), *resample,
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32).reshape(-1, 2), sample_rate


def decode_raw(path: Path) -> np.ndarray:
    """Audio as players that ignore gapless info hear it (the encoder's silent samples kept)."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-flags2", "+skip_manual", "-i", str(path), "-map", "0:a:0",
                          *_stereo_args(_stream(path)[1]), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32).reshape(-1, 2)


def prepare_mp3(audio: np.ndarray, layout: Mp3Layout) -> tuple[np.ndarray, bool]:
    """(audio to give LAME, write the gapless header?) so the new file keeps the source's timing."""
    if layout.delay == LAME_DELAY:
        return audio, True
    if layout.delay is None:
        return audio[LAME_TOTAL_DELAY:], False
    raise UnsupportedFile(f"MP3 encoder delay {layout.delay} (only {LAME_DELAY} or none are handled)")


def encode_mp3(audio: np.ndarray, sample_rate: int, gapless_header: bool, work: Path) -> bytes:
    """MP3 320k CBR, LAME quality 2 (its recommended setting), no tags (they are copied from the source).
    Quality 0 took 3x longer (21 s vs 7.7 s for 6 minutes) for the same measured error (−39.1 vs −39.0 dB, 2026-11-11).
    Written to the file `work` first: ffmpeg fills in the gapless header at the end, which a pipe doesn't allow."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(sample_rate), "-ac", "2", "-i", "-",
           "-c:a", "libmp3lame", "-b:a", "320k", "-compression_level", "2",
           "-id3v2_version", "0", "-write_id3v1", "0", "-write_xing", "1" if gapless_header else "0",
           "-f", "mp3", str(work)]
    try:
        subprocess.run(cmd, input=np.ascontiguousarray(audio, np.float32).tobytes(), capture_output=True, check=True)
        return work.read_bytes()
    finally:
        work.unlink(missing_ok=True)


def build_mp3(frames: bytes, layout: Mp3Layout) -> bytes:
    return layout.id3v2 + frames + layout.id3v1


# WAV / AIFF

@dataclass
class PcmLayout:
    data_offset: int  # where the samples start in the file
    data_size: int
    bits: int
    big_endian: bool
    float: bool
    channels: int = 2


def pcm_layout(path: Path) -> PcmLayout:
    data = path.read_bytes()
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return _riff_layout(data)
    if data[:4] == b"FORM" and data[8:12] in (b"AIFF", b"AIFC"):
        return _aiff_layout(data)
    raise UnsupportedFile("not a WAV or AIFF file")


def _chunks(data: bytes, start: int, big_endian: bool):
    order = "big" if big_endian else "little"
    i = start
    while i + 8 <= len(data):
        cid, size = data[i : i + 4], int.from_bytes(data[i + 4 : i + 8], order)
        yield cid, i + 8, size
        i += 8 + size + (size & 1)


def _riff_layout(data: bytes) -> PcmLayout:
    fmt = layout = None
    for cid, off, size in _chunks(data, 12, False):
        if cid == b"fmt ":
            tag, bits = int.from_bytes(data[off : off + 2], "little"), int.from_bytes(data[off + 14 : off + 16], "little")
            if tag == 0xFFFE:  # WAVE_FORMAT_EXTENSIBLE: the real format is in the sub-format GUID
                tag = int.from_bytes(data[off + 24 : off + 26], "little")
            channels = int.from_bytes(data[off + 2 : off + 4], "little")
            fmt = (tag, bits, channels)
        elif cid == b"data":
            layout = (off, size)
    if not fmt or not layout:
        raise UnsupportedFile("WAV without fmt or data chunk")
    tag, bits, channels = fmt
    if channels not in (1, 2) or tag not in (1, 3) or bits not in (16, 24, 32):
        raise UnsupportedFile(f"WAV format {tag}, {bits}-bit, {channels} channels")
    return PcmLayout(layout[0], layout[1], bits, False, tag == 3, channels)


def _aiff_layout(data: bytes) -> PcmLayout:
    bits = channels = None
    layout, little = None, False
    aifc = data[8:12] == b"AIFC"
    for cid, off, size in _chunks(data, 12, True):
        if cid == b"COMM":
            channels = int.from_bytes(data[off : off + 2], "big")
            bits = int.from_bytes(data[off + 6 : off + 8], "big")
            little = aifc and data[off + 18 : off + 22] == b"sowt"  # "twos" backwards: the samples as in a WAV
            if aifc and not little and data[off + 18 : off + 22] not in (b"NONE", b"twos"):
                raise UnsupportedFile(f"AIFC compression {data[off + 18 : off + 22]!r}")
        elif cid == b"SSND":
            sample_offset = int.from_bytes(data[off : off + 4], "big")
            layout = (off + 8 + sample_offset, size - 8 - sample_offset)
    if channels not in (1, 2) or bits not in (16, 24, 32) or not layout:
        raise UnsupportedFile(f"AIFF {bits}-bit, {channels} channels")
    return PcmLayout(layout[0], layout[1], bits, not little, False, channels)


def to_pcm(audio: np.ndarray, layout: PcmLayout, rng: np.random.Generator | None = None) -> bytes:
    """Float audio → the file's sample format. Integer formats get TPDF dither (rounding noise without distortion)."""
    if layout.channels == 1:  # a mono file, decoded on both sides: one of them back
        audio = audio[:, :1]
    if layout.float:
        return audio.astype("<f4").tobytes()
    full = 2 ** (layout.bits - 1)
    rng = rng or np.random.default_rng()
    dither = rng.random(audio.shape) - rng.random(audio.shape) if layout.bits < 32 else 0
    ints = np.clip(np.round(audio.astype(np.float64) * full + dither), -full, full - 1).astype(np.int32)
    order = ">" if layout.big_endian else "<"
    if layout.bits == 16:
        return ints.astype(f"{order}i2").tobytes()
    if layout.bits == 32:
        return ints.astype(f"{order}i4").tobytes()
    b = ints.astype(f"{order}i4").view(np.uint8).reshape(-1, 4)  # 24-bit: drop the padding byte
    return (b[:, 1:] if layout.big_endian else b[:, :3]).tobytes()


def build_pcm(source: bytes, layout: PcmLayout, samples: bytes) -> bytes:
    if len(samples) != layout.data_size:
        raise ValueError(f"new audio is {len(samples)} bytes, the file's audio chunk {layout.data_size}")
    return source[: layout.data_offset] + samples + source[layout.data_offset + layout.data_size :]


def rebuild_pcm(source: bytes, layout: PcmLayout, samples: bytes) -> bytes:
    """`build_pcm` for audio of another length: the sizes written in the file follow, every other chunk is kept."""
    big = source[:4] == b"FORM"
    order = "big" if big else "little"
    frame = layout.channels * layout.bits // 8
    count = (len(samples) // frame).to_bytes(4, order)
    out = [source[:12]]
    for cid, off, size in _chunks(source, 12, big):
        body = source[off : off + size]
        if cid == (b"SSND" if big else b"data"):
            body = source[off : layout.data_offset] + samples
        elif cid == b"COMM":  # AIFF: its number of samples per channel
            body = body[:2] + count + body[6:]
        elif cid == b"fact":  # the same, in some WAVs
            body = count + body[4:]
        out.append(cid + len(body).to_bytes(4, order) + body + b"\x00" * (len(body) & 1))
    data = b"".join(out)
    return data[:4] + (len(data) - 8).to_bytes(4, order) + data[8:]


def offset(a: np.ndarray, b: np.ndarray, start: int, length: int) -> int:
    """Lag (in samples) between two versions of the same audio, from a window of `length` samples. 0 = aligned."""
    x = a[start : start + length].mean(axis=1).astype(np.float64)
    y = b[start : start + length].mean(axis=1).astype(np.float64)
    n = len(x) + len(y)
    corr = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(y, n)), n)
    k = int(np.argmax(corr))
    return k if k < n // 2 else k - n
