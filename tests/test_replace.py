import numpy as np
import pytest
from mutagen.id3 import ID3

from masterz import audio_io, master, replace, tags
from masterz.classify import classify
from masterz.measure import measure
from tests.test_master import MARKERS, SR, add_serato_tags, ffmpeg_write, music


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(master, "BACKUP_DIR", tmp_path / "backup")
    monkeypatch.setattr(master, "LOG_FILE", tmp_path / "backup" / "log.jsonl")
    monkeypatch.setattr(master, "serato_running", lambda: False)
    (tmp_path / "lib").mkdir()
    (tmp_path / "new").mkdir()


def old_track(tmp_path, x=None):
    """The library's copy: a 128k MP3 with Serato's tags."""
    f = tmp_path / "lib" / "track.mp3"
    ffmpeg_write(music() if x is None else x, f, "-c:a", "libmp3lame", "-b:a", "128k")
    t = ID3()
    add_serato_tags(t)
    t.save(f, v2_version=3)
    return f


def new_copy(tmp_path, x, *args, name="better.mp3"):
    f = tmp_path / "new" / name
    ffmpeg_write(x, f, *(args or ("-c:a", "libmp3lame", "-b:a", "320k")))
    return f


def other_song(seconds=40):
    rng = np.random.default_rng(99)
    return (rng.normal(0, 0.1, (SR * seconds, 2))).astype(np.float32)


def test_align_sign():
    x = music()
    late = replace.shift(x, 500)  # 500 samples of silence in front
    lag, sim = replace.align(late, x, len(x) // 2, SR * 5)
    assert lag == 500 and sim > 0.99
    assert np.array_equal(replace.shift(late, -500), x)


def test_same_master_lines_up_and_is_kept_as_is(tmp_path):
    old = old_track(tmp_path)
    new = new_copy(tmp_path, music())
    c = replace.check(old, new, measure(old))
    assert c.ok and c.lossless and c.lag_samples == 0
    assert c.quality == "MP3 320k" and not c.redownload

    r = replace.replace_track(old, new, measure(old))

    assert r.lossless
    data = old.read_bytes()
    assert replace._mp3_frames(data) == replace._mp3_frames(new.read_bytes())  # no re-encode
    t = ID3(old)
    assert t["GEOB:Serato Markers2"].data == MARKERS
    assert t["TXXX:SERATO_PLAYCOUNT"].text == ["23"]
    assert measure(old).bitrate_kbps == 320
    assert replace.replaced_path(old).exists()


@pytest.mark.parametrize("how", ["no-gapless-header", "starts-25ms-early", "starts-25ms-late", "flac"])
def test_offset_copy_is_shifted_into_place(tmp_path, how):
    x = music()
    old = old_track(tmp_path, x)
    if how == "no-gapless-header":
        new = new_copy(tmp_path, x, "-c:a", "libmp3lame", "-b:a", "320k", "-write_xing", "0")
    elif how == "flac":
        new = new_copy(tmp_path, replace.shift(x, 300), "-c:a", "flac", name="better.flac")
    else:
        new = new_copy(tmp_path, replace.shift(x, -1102 if how.endswith("early") else 1102))

    c = replace.check(old, new, measure(old))
    assert c.ok and not c.lossless and c.lag_samples != 0

    replace.replace_track(old, new, measure(old))

    backup = replace.replaced_path(old)
    for decode in (lambda p: audio_io.decode(p)[0], audio_io.decode_raw):
        lag, _ = replace.align(decode(backup), decode(old), SR * 20, SR * 10)
        assert abs(lag) <= SR // 1000
    assert ID3(old)["GEOB:Serato Markers2"].data == MARKERS


def test_refuses_another_song(tmp_path):
    old = old_track(tmp_path)
    c = replace.check(old, new_copy(tmp_path, other_song()), measure(old))
    assert not c.ok and "same recording" in c.problem
    with pytest.raises(replace.ReplaceError):
        replace.replace_track(old, new_copy(tmp_path, other_song(), name="b.mp3"), measure(old))
    assert not replace.replaced_path(old).exists()


def test_refuses_a_different_speed(tmp_path):
    x = music()
    old = old_track(tmp_path, x)
    n = len(x)
    t = np.arange(int(n / 1.002)) * 1.002  # 0.2% faster: 40 ms off by the end of 40 s
    faster = np.stack([np.interp(t, np.arange(n), x[:, ch]) for ch in (0, 1)], axis=1).astype(np.float32)
    c = replace.check(old, new_copy(tmp_path, faster), measure(old))
    assert not c.ok and ("drifts" in c.problem or "same recording" in c.problem)


def test_a_slightly_other_speed_is_matched(tmp_path):
    """Drifters Inc. – Rubberfunk: the same master through another clock, 0.003% apart. Here 0.005%, 0.1 s late.
    Little noise: like real music (91% alike on Rubberfunk), unlike pure noise, it still matches over a 20 s window."""
    x = music(noise=0.01)
    old = old_track(tmp_path, x)
    n = len(x)
    t = np.arange(int(n / 1.00005)) * 1.00005
    faster = np.stack([np.interp(t, np.arange(n), x[:, ch]) for ch in (0, 1)], axis=1).astype(np.float32)
    new = new_copy(tmp_path, replace.shift(faster, SR // 10))
    old_m = measure(old)
    c = replace.check(old, new, old_m)
    assert c.ok, c.problem
    assert c.timing == "speed" and c.needs_ok
    assert c.speed_ratio == pytest.approx(1.00005, abs=5e-6) and not c.lossless
    with pytest.raises(replace.ReplaceError):  # never without the owner's OK
        replace.replace_track(old, new, old_m)
    r = replace.replace_track(old, new, old_m, repair=True)  # checks the timing in both decoding modes after writing
    assert not r.lossless and tags.frames_snapshot(old)["GEOB:Serato Markers2"][1].endswith(MARKERS)


def test_a_long_extra_start_is_proposed(tmp_path):
    x = music()
    old = old_track(tmp_path, x)
    c = replace.check(old, new_copy(tmp_path, replace.shift(x, 3 * SR)), measure(old))
    assert c.ok and c.needs_ok and c.start_s == pytest.approx(-3.0, abs=0.01)  # 3 s more at the start: cut


def test_holes_are_found_and_filled(tmp_path):
    """Basement Jaxx – Fly Life: the new copy lost whole MP3 blocks (52, 52, 26 ms) in three places."""
    x = music(seconds=60, noise=0.01)
    old = old_track(tmp_path, x)
    frame = 1152
    damaged = np.concatenate([x[: 25 * SR], x[25 * SR + 2 * frame : 45 * SR], x[45 * SR + frame :]])
    new = new_copy(tmp_path, replace.shift(damaged, SR // 10))
    old_m = measure(old)
    c = replace.check(old, new, old_m)
    assert c.ok and c.timing == "holes" and c.needs_ok, c.problem
    assert [round(h["ms"]) for h in c.holes] == [52, 26]
    assert [h["at_s"] for h in c.holes] == [pytest.approx(25.0, abs=0.05), pytest.approx(45.0, abs=0.05)]
    r = replace.replace_track(old, new, old_m, repair=True)  # timing checked every few seconds after writing
    assert not r.lossless


def test_too_many_jumps_are_refused(tmp_path):
    x = music(seconds=120, noise=0.01)
    old = old_track(tmp_path, x)
    cuts = [15, 30, 45, 60, 75, 90]  # 6 holes: a badly damaged copy, or another edit
    parts, last = [], 0
    for t in cuts:
        parts.append(x[last : t * SR])
        last = t * SR + 1152
    damaged = np.concatenate(parts + [x[last:]])
    c = replace.check(old, new_copy(tmp_path, damaged), measure(old))
    assert not c.ok and ("jumps" in c.problem or "drifts" in c.problem) and c.quality  # refused, quality still shown


def test_only_mp3_for_now(tmp_path):
    f = tmp_path / "lib" / "a.wav"
    ffmpeg_write(music(), f, "-c:a", "pcm_s16le")
    c = replace.check(f, new_copy(tmp_path, music()), measure(f))
    assert not c.ok and "MP3 only" in c.problem


def test_undo_one_step_at_a_time(tmp_path):
    old = old_track(tmp_path)
    m = measure(old)
    master.master_track(old, m, classify(m))  # the old copy was mastered before
    pre_master = master.backup_path(old).read_bytes()

    new = new_copy(tmp_path, music())
    replace.replace_track(old, new, measure(old))
    assert replace.replaced_path(old).read_bytes() == pre_master  # the very first file is kept
    assert not master.backup_path(old).exists()
    assert tags.read_masterz(old) is None  # the new audio isn't mastered
    new_unmastered = old.read_bytes()

    m2 = measure(old)
    master.master_track(old, m2, classify(m2))
    assert tags.read_masterz(old)

    assert replace.undo_step(old) == "new copy restored, not mastered"
    assert old.read_bytes() == new_unmastered
    assert replace.undo_step(old) == "old file put back"
    assert old.read_bytes() == pre_master
    assert not replace.replaced_path(old).exists() and not master.backup_path(old).exists()
    with pytest.raises(master.MasterzError):
        replace.undo_step(old)


def test_an_old_track_with_a_delay_of_0_is_replaced(tmp_path):
    """The old file's header says 0 (an MP3 without header copied by ffmpeg): re-encoded on the timing of players
    that read the header; the others get it 576 samples later, as when mastering."""
    import subprocess
    x = music()
    bare = tmp_path / "bare.mp3"
    ffmpeg_write(x, bare, "-c:a", "libmp3lame", "-b:a", "128k", "-write_xing", "0")
    old = tmp_path / "lib" / "track.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(bare), "-c", "copy", str(old)], check=True)
    t = ID3()
    add_serato_tags(t)
    t.save(old, v2_version=3)
    assert audio_io.mp3_layout(old).delay == 0
    new = new_copy(tmp_path, replace.shift(x, 1102))

    replace.replace_track(old, new, measure(old))

    backup = replace.replaced_path(old)
    lag, _ = replace.align(audio_io.decode(backup)[0], audio_io.decode(old)[0], SR * 20, SR * 10)
    assert abs(lag) <= SR // 1000
    lag, _ = replace.align(audio_io.decode_raw(backup), audio_io.decode_raw(old), SR * 20, SR * 10)
    assert abs(lag + 576) <= SR // 1000
    assert ID3(old)["GEOB:Serato Markers2"].data == MARKERS
