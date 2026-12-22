"""What every kind of file keeps through Masterz: tags other programs read, bit depth, mono, AIFF variants (2026-12-22)."""

import subprocess
from pathlib import Path

import pytest
from mutagen.aiff import AIFF
from mutagen.id3 import ID3
from mutagen.wave import WAVE

from masterz import add, audio_io, master, serato, tags
from masterz.classify import Rules, classify
from masterz.measure import measure
from tests.test_add import sandbox  # noqa: F401 (fixture)
from tests.test_master import ffmpeg_write, music

RULES = Rules(min_cutoff_khz=0)  # the synthetic track has no real treble
TAGS = ("-metadata", "title=Bé", "-metadata", "artist=Aa", "-metadata", "album=Keep me")


@pytest.fixture(autouse=True)
def no_crates(monkeypatch):
    monkeypatch.setattr(serato, "list_crates", lambda *a: [])
    monkeypatch.setattr(add, "_to_trash", lambda p: p.unlink())


def add_as(src, folder, fmt="mp3"):
    """Added, then converted by mastering when it has to be."""
    added = add.add_track(src, src.name, RULES, folder=folder, fmt=fmt)
    if not added.becomes:
        return Path(added.path)
    outcome, message, after, _ = add.convert_one(Path(added.path), measure(Path(added.path)), RULES, added.becomes)
    assert outcome == "done", message
    return Path(after["path"])


def probe(path, entry):
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", f"stream={entry}",
                           "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip()


def names(id3):
    return str(id3["TIT2"]), str(id3["TPE1"]), str(id3["TALB"])


def test_a_converted_aiff_has_tags_other_programs_read(sandbox):
    src = sandbox / "dl.flac"
    ffmpeg_write(music(10), src, "-c:a", "flac", *TAGS)
    path = add_as(src, sandbox / "out", "aiff")
    assert names(AIFF(path).tags) == ("BÉ", "AA", "Keep me")


def test_an_aiff_written_before_the_fix_is_repaired(tmp_path):
    f = tmp_path / "a.aiff"
    ffmpeg_write(music(2), f, "-c:a", "pcm_s16be")
    f.write_bytes(tags.write_tag(f.read_bytes(), tags.Tag(3, [add._text_frame("TIT2", "X")], 0)).replace(b"ID3 ", b"id3 "))
    assert AIFF(f).tags is None  # as Masterz wrote it
    f.write_bytes(tags.write_tag(f.read_bytes(), tags.read_tag(f.read_bytes())))
    assert str(AIFF(f).tags["TIT2"]) == "X"


@pytest.mark.parametrize("fmt", ["mp3", "aiff", "wav"])
def test_a_wav_tagged_in_its_info_chunk(sandbox, fmt):
    src = sandbox / "dl.wav"
    ffmpeg_write(music(10), src, "-c:a", "pcm_s16le", *TAGS)
    path = add_as(src, sandbox / "out", fmt)
    read = {"mp3": ID3, "aiff": lambda p: AIFF(p).tags, "wav": lambda p: WAVE(p).tags}[fmt]
    assert names(read(path)) == ("BÉ", "AA", "Keep me")
    assert path.stem == "Aa - Bé"


def test_ogg_keeps_its_album(sandbox):
    src = sandbox / "dl.opus"
    ffmpeg_write(music(10), src, "-c:a", "libopus", "-b:a", "256k", *TAGS)
    path = add_as(src, sandbox / "out")
    assert names(ID3(path)) == ("BÉ", "AA", "Keep me")


@pytest.mark.parametrize("args,bits", [(("-c:a", "flac", "-sample_fmt", "s16"), 16), (("-c:a", "flac", "-sample_fmt", "s32"), 24),
                                       (("-c:a", "pcm_f32be", "-f", "aiff"), 24)])
def test_bit_depth_is_kept(sandbox, args, bits):
    src = sandbox / ("dl.flac" if "flac" in args else "dl.aiff")
    ffmpeg_write(music(5), src, *args)
    tmp = sandbox / "out.wav"
    add.to_pcm(src, tmp, ".wav")
    assert probe(tmp, "codec_name") == f"pcm_s{bits}le"


@pytest.mark.parametrize("name,args", [("m.wav", ("-c:a", "pcm_s16le", "-ac", "1")), ("m.aiff", ("-c:a", "pcm_s24be", "-ac", "1")),
                                       ("s.aiff", ("-c:a", "pcm_s16le"))])  # the last: AIFC "sowt", little-endian
def test_mono_and_little_endian_aiff_are_mastered(sandbox, name, args):
    f = sandbox / name
    ffmpeg_write(music(20, level=0.12, noise=0.04), f, *args)
    kind = probe(f, "codec_name,channels")
    m = measure(f)
    r = master.master_track(f, m, classify(m, RULES), RULES)
    assert probe(f, "codec_name,channels") == kind
    assert r.lufs_after > m.lufs + 1 and r.true_peak_after <= RULES.ceiling_dbtp


def test_a_mono_file_reads_at_its_own_level(tmp_path):
    f = tmp_path / "m.wav"
    x = music(5)
    x[:, 1] = x[:, 0]
    ffmpeg_write(x, f, "-c:a", "pcm_f32le", "-af", "pan=mono|c0=c0")
    audio, _ = audio_io.decode(f)
    assert abs(audio - x).max() < 1e-6
    assert abs(measure(f).sample_peak - master.db(float(abs(x).max()))) < 0.1
