from masterz.classify import (BRING_UP, CLIPPED, FAKE_QUALITY, IN_RANGE, LOUD, LOW_BITRATE, DENSE, TURN_DOWN, Rules,
                              classify)
from masterz.measure import Measurement


def track(lufs=-11.0, true_peak=-1.0, bitrate=320, cutoff=20.3, overs=0.0, codec="mp3") -> Measurement:
    return Measurement(path="x.mp3", codec=codec, bitrate_kbps=bitrate, sample_rate=44100, duration_s=360,
                       lufs=lufs, lra=5, true_peak=true_peak, sample_peak=true_peak, overs_per_min=overs,
                       cutoff_khz=cutoff)


def test_within_tolerance_is_untouched():
    assert classify(track(lufs=-11.9)).verdict == IN_RANGE
    assert classify(track(lufs=-10.1)).verdict == IN_RANGE


def test_quiet_track_is_brought_up_to_the_punch_floor():
    v = classify(track(lufs=-14))
    assert (v.verdict, v.gain_db) == (BRING_UP, 2.0)  # to -12: peaks at -1 leave 11 dB of punch
    assert classify(track(lufs=-14), Rules(punch_floor_db=9)).gain_db == 3.0  # a lower floor allows the target


def test_loud_mp3_is_turned_down_in_mp3gain_steps():
    assert classify(track(lufs=-8, true_peak=3)).gain_db == -3.0  # 2 steps of 1.5 dB
    assert classify(track(lufs=-9.6, true_peak=3)).gain_db == -1.5  # at least one step
    assert classify(track(lufs=-6.6, true_peak=5)).gain_db == -4.5  # 4.4 dB → 3 steps


def test_dense_master_is_turned_down_less():
    krisp = classify(track(lufs=-8.7, true_peak=0.4))  # 9.1 dB between peak and loudness
    assert DENSE in krisp.flags and not krisp.redownload
    assert krisp.gain_db == -1.5  # to about -10.2 instead of -11.7


def test_loud_wav_is_turned_down_exactly():
    v = classify(track(lufs=-8.3, true_peak=3, codec="pcm_s16le", bitrate=None))
    assert (v.verdict, v.gain_db) == (TURN_DOWN, -2.7)


def test_turning_down_can_be_switched_off():
    assert classify(track(lufs=-7), Rules(turn_down=False)).verdict == LOUD


def test_redownload_flags():
    assert classify(track(bitrate=192)).flags == [LOW_BITRATE]
    assert classify(track(cutoff=16.5)).flags == [FAKE_QUALITY]
    assert classify(track(codec="pcm_s16le", bitrate=None, cutoff=15.3)).flags == [FAKE_QUALITY]
    assert CLIPPED in classify(track(overs=20000)).flags
    assert classify(track(overs=20000)).redownload


