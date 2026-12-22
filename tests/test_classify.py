from masterz.classify import (BRING_UP, CLIPPED, FAKE_QUALITY, IN_RANGE, LOUD, LOW_BITRATE, DENSE, TURN_DOWN, Rules,
                              classify, is_stale)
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


def test_a_loud_mp3_clipped_once_decoded_is_turned_down_not_redownloaded():
    gruve = classify(track(lufs=-7.3, true_peak=1.1, overs=32807))  # sample peak +1.1, turned down 3 dB
    assert (gruve.verdict, gruve.gain_db) == (TURN_DOWN, -3.0)
    assert CLIPPED in gruve.flags and gruve.fixed == [CLIPPED] and not gruve.redownload
    assert not classify(track(lufs=-9.0, true_peak=1.9, overs=6537)).redownload  # Saeed & Palash: 0.4 overs left at −1.5
    assert classify(track(lufs=-14, true_peak=1.1, overs=20000)).redownload  # brought up: the overs stay
    assert classify(track(lufs=-7.3, true_peak=1.1, overs=20000, codec="pcm_s16le", bitrate=None)).redownload  # cut in the file
    assert classify(track(lufs=-7.3, true_peak=1.1, overs=20000, bitrate=192)).redownload  # still a poor file





def test_the_minimum_quality_is_the_users_to_set():
    from masterz.classify import LOSSLESS_ONLY_KBPS

    assert LOW_BITRATE not in classify(track(bitrate=256)).flags  # default minimum: 224k
    assert LOW_BITRATE in classify(track(bitrate=192)).flags
    assert LOW_BITRATE not in classify(track(bitrate=192), Rules(min_bitrate_kbps=160)).flags
    # a library of WAV files: every MP3, even a real 320k, is below the minimum; lossless files never are
    wav_library = Rules(min_bitrate_kbps=LOSSLESS_ONLY_KBPS)
    assert classify(track(bitrate=320), wav_library).redownload
    assert not classify(track(bitrate=None, codec="pcm_s16le"), wav_library).redownload


# A mastered track the settings no longer suit (owner, 2026-12-07)

def info(mode, before, after, **recipe):
    return {"v": 1, "mode": mode, "lufs_before": before, "lufs_after": after, **recipe}


def test_same_settings_are_never_stale():
    r = Rules()
    assert not is_stale(info("bring-up", -19.0, -12.0, aim=-12.0, budget=4.5), r)
    assert not is_stale(info("turn-down", -8.0, -11.0, aim=-11.0, dense=False), r)


def test_a_new_verdict_for_the_original_is_stale():
    assert is_stale(info("bring-up", -12.5, -12.0, aim=-12.0, budget=4.5), Rules(target_lufs=-13.0))  # now in range
    assert is_stale(info("turn-down", -8.0, -11.0, aim=-11.0, dense=False), Rules(turn_down=False))  # loud, kept
    assert is_stale(info("turn-down", -8.0, -11.0, aim=-11.0, dense=False), Rules(target_lufs=-6.0))  # now quieter than it


def test_a_moved_target_leaves_a_track_still_in_range_alone():
    turned_down = info("turn-down", -8.0, -11.0, aim=-11.0, dense=False)
    assert not is_stale(turned_down, Rules(target_lufs=-10.0))  # −11 is within −10 ± 1
    assert is_stale(turned_down, Rules(target_lufs=-9.0))  # −11 is now 2 LU under it
    assert is_stale(info("turn-down", -8.0, -9.0, aim=-9.0, dense=True), Rules(target_lufs=-13.0))


def test_a_bring_up_follows_its_aim_and_budget_not_the_target_alone():
    brought = info("bring-up", -19.0, -12.0, aim=-12.0, budget=4.5)
    assert not is_stale(brought, Rules(target_lufs=-10.0, punch_floor_db=11.0))  # the punch floor still caps the aim at −12
    assert is_stale(brought, Rules(target_lufs=-10.0, punch_floor_db=9.0))  # aim −10: −12 is 2 LU under it
    assert is_stale(info("bring-up", -19.0, -13.5, aim=-12.0, budget=4.5), Rules(limit_budget_db=6.0))  # more room now, still under


def test_an_old_tag_without_a_recipe_is_stale_only_outside_the_range():
    old = info("bring-up", -19.0, -12.0)
    assert not is_stale(old, Rules())
    assert is_stale(old, Rules(target_lufs=-8.0))
    assert not is_stale({"v": 1}, Rules())  # nothing to go on
    assert not is_stale(old | {"lufs_after": -12.4, "from": "FLAC"}, Rules())  # written by an add: no recipe, no original
