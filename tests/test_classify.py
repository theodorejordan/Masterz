from masterz.classify import (AUTO, CLIPPED, FAKE_QUALITY, KEEP_DYNAMICS, LOW_BITRATE, MASTERED, REWORK, SQUASHED,
                              classify)
from masterz.measure import Measurement


def track(lufs=-9.0, true_peak=-1.0, bitrate=320, cutoff=20.3, overs=0.0, codec="mp3") -> Measurement:
    return Measurement(path="x.mp3", codec=codec, bitrate_kbps=bitrate, sample_rate=44100, duration_s=360,
                       lufs=lufs, lra=5, true_peak=true_peak, sample_peak=true_peak, overs_per_min=overs,
                       cutoff_khz=cutoff)


def test_loud_enough_is_untouched_even_when_louder():
    assert classify(track(lufs=-9.8)).verdict == MASTERED
    assert classify(track(lufs=-6.5, true_peak=0.5)).verdict == MASTERED


def test_quiet_track_with_headroom_needs_little_limiting():
    v = classify(track(lufs=-12, true_peak=-3))  # +3 dB of gain puts the peak at 0, 1 dB over the ceiling
    assert (v.verdict, v.gain_db, v.limit_db) == (AUTO, 3.0, 1.0)


def test_limiting_bands():
    assert classify(track(lufs=-13, true_peak=0)).verdict == REWORK  # 5 dB
    assert classify(track(lufs=-16, true_peak=0)).verdict == KEEP_DYNAMICS  # 8 dB


def test_redownload_flags():
    assert classify(track(bitrate=192)).flags == [LOW_BITRATE]
    assert classify(track(cutoff=16.5)).flags == [FAKE_QUALITY]
    assert classify(track(codec="pcm_s16le", bitrate=None, cutoff=15.3)).flags == [FAKE_QUALITY]
    assert classify(track(overs=20000)).redownload
    assert CLIPPED in classify(track(overs=20000)).flags


def test_squashed_is_informational_only():
    v = classify(track(lufs=-6, true_peak=0))
    assert v.flags == [SQUASHED] and not v.redownload
