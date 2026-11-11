"""What to do with a measured track. Pure rules, values in `Rules` (docs/DECISIONS.md > Mastering rules).

Since 2026-11-11 (real limiter on the 2027 crates): gentle limiting only brings quiet house/disco tracks up by
+1 to +2 LU, so the target is where most tracks can meet without squashing (−11 LUFS by default), and tracks louder
than that are turned down to it (lossless for MP3).
"""

from dataclasses import dataclass, field

from masterz.measure import Measurement

# Verdicts
IN_RANGE = "in-range"  # within target ± tolerance: never touched
BRING_UP = "bring-up"  # quieter: gain + at most `limit_budget_db` of limiting, up to `bring_up_aim`
TURN_DOWN = "turn-down"  # louder: gain down only (no limiter); for MP3 lossless, in steps of 1.5 dB
LOUD = "loud"  # louder, and turning down is switched off: never touched

# Flags: reasons to look for a better copy of the track (the re-download list)
LOW_BITRATE = "low-bitrate"
FAKE_QUALITY = "fake-quality"  # bitrate or WAV says high quality, the missing treble says otherwise (made from a worse file)
CLIPPED = "clipped"
DENSE = "dense"  # dense master: little room between peaks and average (Krisp – Sunlight: 9.1 dB). Turned down less
REDOWNLOAD_FLAGS = {LOW_BITRATE, FAKE_QUALITY, CLIPPED}

MIN_BRING_UP_DB = 0.5  # LU: a bring-up that gains less isn't worth a re-encode (owner, 2026-11-11)
MP3GAIN_STEP_DB = 1.5  # an MP3's volume can be changed without re-encoding, in steps of 1.5 dB


@dataclass(frozen=True)
class Rules:
    target_lufs: float = -11.0
    tolerance_lu: float = 1.0  # within target ± tolerance: left alone
    turn_down: bool = True  # turn louder tracks down to the target
    ceiling_dbtp: float = -1.0  # true peak of a file Masterz writes
    limit_budget_db: float = 4.5  # most limiting when bringing a track up: 3 transparent, 4-5 fine on punchy tracks, 6+ softens the kick
    punch_floor_db: float = 11.0  # a track brought up keeps at least this much punch; peaks end at the ceiling, so this
    # caps its loudness at ceiling - floor (−12 with the defaults): the bottom of the target range (owner, 2026-11-11)
    min_bitrate_kbps: int = 224  # 192k and below go to the re-download list
    min_cutoff_khz: float = 18.5  # a real 256-320k MP3 keeps content up to about 19-20 kHz
    max_overs_per_min: float = 5000.0  # about 0.1% of the samples above 0 dBFS once decoded
    dense_plr: float = 9.5  # below: a dense master (a third of the loud tracks of the 2027 crates)


@dataclass
class Verdict:
    verdict: str
    gain_db: float  # planned gain: down for turn-down (1.5 dB steps for MP3), the wish for bring-up
    flags: list[str] = field(default_factory=list)

    @property
    def redownload(self) -> bool:
        return any(f in REDOWNLOAD_FLAGS for f in self.flags)

    @property
    def touched(self) -> bool:
        return self.verdict in (BRING_UP, TURN_DOWN)


def flags_for(m: Measurement, rules: Rules) -> list[str]:
    flags = []
    if m.bitrate_kbps is not None and m.bitrate_kbps < rules.min_bitrate_kbps:
        flags.append(LOW_BITRATE)
    elif m.cutoff_khz < rules.min_cutoff_khz:
        flags.append(FAKE_QUALITY)
    if m.overs_per_min > rules.max_overs_per_min:
        flags.append(CLIPPED)
    if m.plr < rules.dense_plr:
        flags.append(DENSE)
    return flags


def turn_down_gain(m: Measurement, rules: Rules) -> float:
    """To the target; a dense master only to the top of the range: turned down, it sounds flatter still (owner, 2026-11-11)."""
    aim = rules.target_lufs + (rules.tolerance_lu if m.plr < rules.dense_plr else 0)
    gain = aim - m.lufs
    if m.codec == "mp3":
        return -max(1, round(-gain / MP3GAIN_STEP_DB)) * MP3GAIN_STEP_DB
    return gain


def classify(m: Measurement, rules: Rules = Rules()) -> Verdict:
    flags = flags_for(m, rules)
    if abs(m.lufs - rules.target_lufs) <= rules.tolerance_lu:
        return Verdict(IN_RANGE, 0.0, flags)
    if m.lufs > rules.target_lufs:
        if not rules.turn_down:
            return Verdict(LOUD, 0.0, flags)
        return Verdict(TURN_DOWN, round(turn_down_gain(m, rules), 2), flags)
    gain = bring_up_aim(rules) - m.lufs
    if gain < MIN_BRING_UP_DB:  # just under the range, but bringing it up wouldn't gain enough to be worth it
        return Verdict(IN_RANGE, 0.0, flags)
    return Verdict(BRING_UP, round(gain, 2), flags)


def bring_up_aim(rules: Rules) -> float:
    """How loud a track brought up may get: the target, or less if the punch floor says so."""
    return min(rules.target_lufs, rules.ceiling_dbtp - rules.punch_floor_db)
