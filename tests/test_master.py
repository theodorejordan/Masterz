import subprocess

import numpy as np
import pytest
from mutagen.id3 import GEOB, ID3, TXXX
from mutagen.aiff import AIFF
from mutagen.wave import WAVE

from masterz import audio_io, master, tags
from masterz.classify import BRING_UP, IN_RANGE, TURN_DOWN, classify
from masterz.measure import measure

SR = 44100
MARKERS = b"\x01\x01" + bytes(range(256)) * 4  # stands for Serato's cues: must come back byte for byte


def music(seconds=40, level=0.2, noise=0.085):
    """A quiet track: kicks every half second over noise, a click every 2 s to check timing."""
    rng = np.random.default_rng(3)
    x = rng.normal(0, noise, (SR * seconds, 2))
    k = np.sin(np.arange(5000) * 2 * np.pi * 55 / SR) * np.exp(-np.arange(5000) / 2000)
    for t in range(0, len(x) - 5000, SR // 2):
        x[t : t + 5000] += k[:, None] * level * (1.6 if (t // (SR // 2)) % 7 == 0 else 1)
    return x.astype(np.float32)


def ffmpeg_write(x, path, *args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", *args, str(path)],
                   input=x.tobytes(), check=True)


def add_serato_tags(holder_tags):
    holder_tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=MARKERS))
    holder_tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Autotags",
                         data=b"\x01\x01124.00\x006.500\x000.000\x00"))
    holder_tags.add(TXXX(encoding=3, desc="SERATO_PLAYCOUNT", text=["23"]))


def make(tmp_path, kind, x=None):
    x = music() if x is None else x
    if kind == "mp3-gapless":
        f = tmp_path / "a.mp3"
        ffmpeg_write(x, f, "-c:a", "libmp3lame", "-b:a", "320k")
    elif kind == "mp3-no-header":
        f = tmp_path / "a.mp3"
        ffmpeg_write(x, f, "-c:a", "libmp3lame", "-b:a", "320k", "-write_xing", "0")
    elif kind == "mp3-delay-0":  # an MP3 without header copied by ffmpeg: a header saying 0 (Soulseek, 2026-12-19)
        f = tmp_path / "a.mp3"
        ffmpeg_write(x, tmp_path / "bare.mp3", "-c:a", "libmp3lame", "-b:a", "320k", "-write_xing", "0")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp_path / "bare.mp3"), "-c", "copy", str(f)], check=True)
    elif kind.startswith("wav"):
        f = tmp_path / "a.wav"
        ffmpeg_write(x, f, "-c:a", "pcm_s24le" if kind == "wav24" else "pcm_s16le")
    else:
        f = tmp_path / "a.aiff"
        ffmpeg_write(x, f, "-c:a", "pcm_s16be")
    if f.suffix == ".mp3":
        t = ID3()
        add_serato_tags(t)
        t.save(f, v2_version=3)
    else:
        h = WAVE(f) if f.suffix == ".wav" else AIFF(f)
        h.add_tags()
        add_serato_tags(h.tags)
        h.save()
    return f


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(master, "BACKUP_DIR", tmp_path / "backup")
    monkeypatch.setattr(master, "LOG_FILE", tmp_path / "backup" / "log.jsonl")
    monkeypatch.setattr(master, "serato_running", lambda: False)


def test_mp3_layout(tmp_path):
    assert audio_io.mp3_layout(make(tmp_path, "mp3-gapless")).delay == 576
    assert audio_io.mp3_layout(make(tmp_path, "mp3-no-header")).delay is None
    assert audio_io.mp3_layout(make(tmp_path, "mp3-delay-0")).delay == 0


@pytest.mark.parametrize("kind", ["mp3-gapless", "mp3-no-header", "mp3-delay-0", "wav16", "wav24", "aiff"])
def test_master_in_place_then_undo(tmp_path, kind):
    f = make(tmp_path, kind)
    original = f.read_bytes()
    m = measure(f)
    v = classify(m)
    assert v.verdict == BRING_UP

    r = master.master_track(f, m, v)

    after = measure(f)
    assert after.lufs == pytest.approx(-12, abs=0.3)  # the punch floor's cap
    assert after.true_peak <= -1.0
    assert classify(after).verdict == IN_RANGE
    t = ID3(f) if f.suffix == ".mp3" else (WAVE(f) if f.suffix == ".wav" else AIFF(f)).tags
    assert t["GEOB:Serato Markers2"].data == MARKERS
    assert t["TXXX:SERATO_PLAYCOUNT"].text == ["23"]
    autogain = float(t["GEOB:Serato Autotags"].data[2:].split(b"\x00")[1])
    assert autogain == pytest.approx(6.5 - (after.lufs - m.lufs), abs=0.01)
    assert tags.read_masterz(f)["lufs_after"] == after.lufs
    if f.suffix != ".mp3":
        assert audio_io.pcm_layout(f).data_size == audio_io.pcm_layout(master.backup_path(f)).data_size
    assert master.backup_path(f).read_bytes() == original
    assert r.lufs_after == after.lufs

    with pytest.raises(master.MasterzError, match="already mastered"):
        master.master_track(f, after, classify(m))

    master.undo(f)
    assert f.read_bytes() == original


def test_delay_0_keeps_the_timing_of_players_that_read_the_header(tmp_path):
    """The source plays 529 samples apart in the two modes: the header readers' timing is kept, the others get the
    new file 576 samples later (the owner's choice, 2026-12-19)."""
    f = make(tmp_path, "mp3-delay-0")
    before, before_raw = audio_io.decode(f)[0], audio_io.decode_raw(f)
    master.master_track(f, measure(f), classify(measure(f)))
    assert audio_io.mp3_layout(f).delay == 576
    start, length = SR * 10, SR * 10
    assert audio_io.offset(before, audio_io.decode(f)[0], start, length) == 0
    assert audio_io.offset(before_raw, audio_io.decode_raw(f), start, length) == -576


@pytest.mark.parametrize("kind", ["mp3-gapless", "mp3-no-header", "wav16"])
def test_loud_track_is_turned_down(tmp_path, kind):
    f = make(tmp_path, kind, music(level=0.45, noise=0.2))
    m = measure(f)
    v = classify(m)
    assert v.verdict == TURN_DOWN
    original_tags = tags.frames_snapshot(f)

    r = master.master_track(f, m, v)

    after = measure(f)
    assert after.lufs == pytest.approx(m.lufs + v.gain_db, abs=0.2)
    assert r.max_reduction_db == 0
    assert tags.frames_snapshot(f).keys() == original_tags.keys()
    master.undo(f)


class Recorder(dict):
    """A shared dict that keeps every value it was given, to see the steps in order."""

    def __init__(self):
        super().__init__()
        self.seen = []

    def __setitem__(self, key, value):
        self.seen.append(value)
        super().__setitem__(key, value)


@pytest.mark.parametrize("kind", ["mp3-gapless", "wav16"])
def test_master_one_reports_its_steps_in_order(tmp_path, kind):
    f = make(tmp_path, kind)
    m = measure(f)
    shared = Recorder()
    outcome, _ = master.master_one(f, m, classify(m), master.Rules(), progress=shared)
    assert outcome == "done"
    steps = [s for s, _ in shared.seen]
    fractions = [x for _, x in shared.seen]
    assert steps[0] == "decoding" and steps[-1] == "writing" and "checking timing" in steps
    assert fractions == sorted(fractions) and all(0 < x < 1 for x in fractions)  # never back, never done before the end


def test_turning_down_without_mp3gain_says_how_to_install_it(tmp_path, monkeypatch):
    f = make(tmp_path, "mp3-gapless", music(level=0.45, noise=0.2))
    m = measure(f)
    monkeypatch.setattr(master.shutil, "which", lambda tool: None)
    outcome, why = master.master_one(f, m, classify(m), master.Rules())
    assert outcome == "failed" and "brew install mp3gain" in why


# Mastered with other settings: made again from the original (owner, 2026-12-07)

def test_the_tag_keeps_the_recipe(tmp_path):
    f = make(tmp_path, "wav16")
    m = measure(f)
    master.master_track(f, m, classify(m))
    info = tags.read_masterz(f)
    assert info["aim"] == -12.0 and info["budget"] == 4.5


@pytest.mark.parametrize("kind", ["mp3-gapless", "wav16"])
def test_redo_makes_the_track_again_from_its_original(tmp_path, kind):
    f = make(tmp_path, kind)
    original = f.read_bytes()
    m = measure(f)
    master.master_track(f, m, classify(m))
    rules = master.Rules(target_lufs=-9.0, punch_floor_db=6.0, limit_budget_db=6.0, min_cutoff_khz=0)  # aim −9 now, the track sits at −12

    outcome, value = master.redo_one(f, rules)

    assert outcome == "done"
    assert value.lufs_before == pytest.approx(m.lufs)  # judged on the original, not on the mastered file
    assert measure(f).lufs > -11.5  # louder than the first mastering got
    assert tags.read_masterz(f)["aim"] == -9.0
    assert master.backup_path(f).read_bytes() == original  # the backup is still the original, never a mastered file
    master.undo(f)
    assert f.read_bytes() == original


def test_a_track_mastered_anyway_is_mastered_again_by_a_redo(tmp_path):
    """On the re-download list but mastered anyway (owner, 2026-12-19): a change of settings makes it again, it doesn't
    just put the original back."""
    f = make(tmp_path, "mp3-gapless")
    flagged = master.Rules(min_bitrate_kbps=10_000, min_cutoff_khz=0)  # "lossless only": every MP3 is flagged
    m = measure(f)
    v = classify(m, flagged)
    assert v.redownload and v.touched
    master.master_track(f, m, v, flagged)
    assert tags.read_masterz(f)["forced"] is True

    outcome, _ = master.redo_one(f, master.Rules(min_bitrate_kbps=10_000, min_cutoff_khz=0, target_lufs=-9.0,
                                                 punch_floor_db=6.0, limit_budget_db=6.0))
    assert outcome == "done" and tags.read_masterz(f)["forced"] is True


def test_a_low_bitrate_track_mastered_anyway_keeps_its_source_quality(tmp_path):
    """Brought up, a 128k MP3 becomes a 320k file: the tag says what it was made from (owner, 2026-12-22)."""
    f = tmp_path / "a.mp3"
    ffmpeg_write(music(), f, "-c:a", "libmp3lame", "-b:a", "128k")
    m = measure(f)
    v = classify(m)
    assert v.redownload and v.verdict == "bring-up"
    master.master_track(f, m, v)
    assert measure(f).quality == "MP3 320k" and tags.read_masterz(f)["source"] == "MP3 128k"

    good = make(tmp_path, "wav16")  # an ordinary track: nothing to keep
    m = measure(good)
    master.master_track(good, m, classify(m))
    assert "source" not in tags.read_masterz(good)


def test_redo_puts_the_original_back_when_it_now_suits_the_settings(tmp_path):
    f = make(tmp_path, "wav16")
    original = f.read_bytes()
    m = measure(f)
    master.master_track(f, m, classify(m))
    outcome, value = master.redo_one(f, master.Rules(target_lufs=m.lufs))  # the original is on target now
    assert outcome == "restored"
    assert f.read_bytes() == original and tags.read_masterz(f) is None


def test_redo_refuses_what_is_not_stale_or_has_no_backup(tmp_path):
    f = make(tmp_path, "wav16")
    m = measure(f)
    master.master_track(f, m, classify(m))
    assert master.redo_one(f, master.Rules()) == ("failed", "its settings haven't changed")
    master.backup_path(f).unlink()
    outcome, why = master.redo_one(f, master.Rules(target_lufs=-9.0, punch_floor_db=6.0))
    assert outcome == "failed" and "no backup" in why
    assert tags.read_masterz(f)  # untouched


def test_redo_works_when_the_original_is_read_only(tmp_path):
    """A read-only original (the demo's linked tracks) makes a read-only backup: the redo must still replace it."""
    f = make(tmp_path, "wav16")
    original = f.read_bytes()
    f.chmod(0o444)
    m = measure(f)
    master.master_track(f, m, classify(m))
    rules = master.Rules(target_lufs=-9.0, punch_floor_db=6.0, limit_budget_db=6.0, min_cutoff_khz=0)
    outcome, _ = master.redo_one(f, rules)
    assert outcome == "done"
    assert master.backup_path(f).read_bytes() == original
