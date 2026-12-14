import json
import os

import pytest
from mutagen.id3 import ID3, TXXX
from mutagen.aiff import AIFF
from mutagen.wave import WAVE

from masterz import report
from tests.test_master import make, music


@pytest.fixture(autouse=True)
def cache_here(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(report, "_ids", {})


def retag(f):
    """What Serato does when it quits: new tags (a longer play count), a new date, the same audio."""
    if f.suffix == ".mp3":
        t = ID3(f)
        t.add(TXXX(encoding=3, desc="SERATO_PLAYCOUNT", text=["24 and a much longer text " * 20]))
        t.save(f, v2_version=3)
    else:
        h = WAVE(f) if f.suffix == ".wav" else AIFF(f)
        h.tags.add(TXXX(encoding=3, desc="SERATO_PLAYCOUNT", text=["24 and a much longer text " * 20]))
        h.save()
    st = f.stat()
    os.utime(f, (st.st_atime, st.st_mtime + 100))


@pytest.mark.parametrize("kind", ["mp3-gapless", "wav16", "aiff"])
def test_the_audio_id_ignores_the_tags(tmp_path, kind):
    f = make(tmp_path, kind)
    before = report.audio_id(f)
    retag(f)
    assert before and report.audio_id(f) == before


def test_the_audio_id_changes_with_the_audio(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a = make(tmp_path / "a", "mp3-gapless")
    b = make(tmp_path / "b", "mp3-gapless", music(level=0.4))
    assert report.audio_id(a) != report.audio_id(b)


def test_a_retagged_track_keeps_its_measurement_without_being_measured_again(tmp_path):
    f = make(tmp_path, "mp3-gapless")
    measured, _ = report.measure_all([f])
    old_key = report.cache_key(f)
    assert report.load_cache()[old_key]["audio"]

    retag(f)
    assert report.cache_key(f) != old_key
    assert report.heal([f]) == []  # found by its audio
    entry = report.load_cache()[report.cache_key(f)]
    assert entry["lufs"] == measured[0].lufs and entry["path"] == str(f)


def test_a_track_whose_audio_changed_is_measured_again(tmp_path):
    f = make(tmp_path, "mp3-gapless")
    report.measure_all([f])
    make(tmp_path, "mp3-gapless", music(level=0.4))  # the same file, new audio (a Replace)
    os.utime(f, (f.stat().st_atime, f.stat().st_mtime + 100))
    assert report.heal([f]) == [f]


def test_measurements_from_before_get_their_audio_id(tmp_path):
    f = make(tmp_path, "mp3-gapless")
    report.cache_file().write_text(json.dumps({report.cache_key(f): {"lufs": -12.0}}))  # an old entry: no audio id

    assert report.backfill_audio_ids() == 1
    assert report.load_cache()[report.cache_key(f)]["audio"] == report.audio_id(f)
