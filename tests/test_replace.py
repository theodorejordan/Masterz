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


# WAV and AIFF (#19): the new copy written as real samples in the old file, its chunks kept

@pytest.mark.parametrize("kind", ["wav16", "wav24", "aiff", "wav-mono", "aiff-sowt"])
@pytest.mark.parametrize("new_format", ["mp3", "flac"])
def test_a_wav_or_aiff_is_replaced_in_its_own_format(tmp_path, kind, new_format):
    import subprocess

    from mutagen.aiff import AIFF
    from mutagen.wave import WAVE

    x = music(20)
    if kind == "wav-mono":
        x[:, 1] = x[:, 0]
    old = tmp_path / "lib" / ("track.wav" if kind.startswith("wav") else "track.aiff")
    codec = {"wav24": "pcm_s24le", "aiff": "pcm_s16be"}.get(kind, "pcm_s16le")
    ffmpeg_write(x, old, "-c:a", codec, *(["-ac", "1"] if kind == "wav-mono" else []))
    Holder = WAVE if old.suffix == ".wav" else AIFF
    h = Holder(old)
    h.add_tags()
    add_serato_tags(h.tags)
    h.save()
    before, original, m = tags.frames_snapshot(old), old.read_bytes(), measure(old)

    # Starts 25 ms late and lasts 1 s longer: another length than the old file, an odd number of samples
    better = np.concatenate([replace.shift(x, 1102), music(1)[: SR - 1]]) * 1.2
    new = new_copy(tmp_path, better, *(("-c:a", "flac") if new_format == "flac" else ("-c:a", "libmp3lame", "-b:a", "320k")),
                   name=f"better.{new_format}")
    c = replace.check(old, new, m)
    assert c.ok and not c.lossless, c.problem
    replace.replace_track(old, new, m, repair=c.needs_ok)

    def stream(p):
        return subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,channels,sample_rate",
                               "-of", "csv=p=0", str(p)], capture_output=True, text=True, check=True)

    s = stream(old)
    assert s.stdout.strip() == f"{codec},{SR},{1 if kind == 'wav-mono' else 2}" and not s.stderr
    after = tags.frames_snapshot(old)
    assert {k for k in before if after.get(k) != before[k]} <= {"GEOB:Serato Autotags"}
    assert Holder(old).tags["GEOB:Serato Markers2"].data == MARKERS
    audio, _ = audio_io.decode(old)
    assert abs(audio_io.offset(x, audio, SR * 5, SR * 5)) <= 1  # the cues don't move
    assert len(audio) > len(x)
    assert abs(Holder(old).info.length - len(audio) / SR) < 0.001  # the sizes in the file follow
    assert abs(measure(old).lufs - m.lufs - 1.6) < 0.5

    # Then mastered like any track, and undone one step at a time
    now = measure(old)
    v = classify(now)
    if v.touched:
        master.master_track(old, now, v)
        assert replace.undo_step(old) == "new copy restored, not mastered"
    assert replace.undo_step(old) == "old file put back" and old.read_bytes() == original


def test_an_mp3_decoding_past_full_scale_is_not_cut(tmp_path):
    old = tmp_path / "lib" / "track.wav"
    ffmpeg_write(music(3), old, "-c:a", "pcm_s16le")
    hot = music(3) * 4
    assert abs(hot).max() > 1
    old.write_bytes(replace._pcm_file(old, hot))
    audio, _ = audio_io.decode(old)
    assert int((abs(audio) > 0.9995).sum()) == 0
    assert np.corrcoef(audio[:, 0], hot[:, 0])[0, 1] > 0.9999


def test_a_flac_cannot_be_replaced(tmp_path):
    old = tmp_path / "lib" / "a.flac"
    ffmpeg_write(music(5), old, "-c:a", "flac")
    c = replace.check(old, new_copy(tmp_path, music(5)), measure(old))
    assert not c.ok and "MP3, WAV and AIFF" in c.problem
