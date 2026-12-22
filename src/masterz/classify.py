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

LOSSLESS_ONLY_KBPS = 10_000  # a minimum no lossy file reaches: only lossless files pass (WAV, AIFF, FLAC…)
MIN_KBPS_CHOICES = (128, 160, 192, 224, 256, 320, LOSSLESS_ONLY_KBPS)
PARALLEL_CHOICES = (1, 2, 3, 4)  # tracks mastered at once (owner, 2026-12-07); the demo is always 1
RENAME_FORMATS = ("artist-title",)  # how Add names a file when renaming is on (owner, 2026-12-07); more later
TARGET_FORMATS = ("mp3", "aiff", "wav")  # what a lossless download becomes when added (add.FORMATS)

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
    # Quality (owner, 2026-12-07): the user says what a good file is. `target_format`: what Add makes of a lossless
    # download; `min_bitrate_kbps`: below it a lossy file is flagged for re-download (LOSSLESS_ONLY_KBPS: every lossy
    # file is). Defaults suit an MP3 library: MP3 320k, 192k and below flagged.
    target_format: str = "mp3"
    # Naming (owner, 2026-12-07): Add renames a download from its tags ("ARTIST - TITLE") unless this is off.
    # Tracks mastered at once: each takes about 1 GB of memory while it works. The hosted demo ignores it (1).
    parallel_tracks: int = 2
    rename_added: bool = True
    rename_format: str = "artist-title"
    min_bitrate_kbps: int = 224
    min_cutoff_khz: float = 18.5  # a real 256-320k MP3 keeps content up to about 19-20 kHz
    max_overs_per_min: float = 5000.0  # about 0.1% of the samples above 0 dBFS once decoded
    dense_plr: float = 9.5  # below: a dense master (a third of the loud tracks of the 2027 crates)


@dataclass
class Verdict:
    verdict: str
    gain_db: float  # planned gain: down for turn-down (1.5 dB steps for MP3), the wish for bring-up
    flags: list[str] = field(default_factory=list)
    fixed: list[str] = field(default_factory=list)  # flags this mastering takes care of: shown, but no reason to re-download

    @property
    def redownload(self) -> bool:
        return any(f in REDOWNLOAD_FLAGS and f not in self.fixed for f in self.flags)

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
    aim = turn_down_aim(m.plr < rules.dense_plr, rules)
    gain = aim - m.lufs
    if m.codec == "mp3":
        return -max(1, round(-gain / MP3GAIN_STEP_DB)) * MP3GAIN_STEP_DB
    return gain


def verdict_for(lufs: float, rules: Rules) -> str:
    """The verdict a loudness alone gets: in range, bring up, turn down or loud. Nothing else is read."""
    if abs(lufs - rules.target_lufs) <= rules.tolerance_lu:
        return IN_RANGE
    if lufs > rules.target_lufs:
        return TURN_DOWN if rules.turn_down else LOUD
    if bring_up_aim(rules) - lufs < MIN_BRING_UP_DB:  # just under the range, but not worth a re-encode
        return IN_RANGE
    return BRING_UP


def classify(m: Measurement, rules: Rules = Rules()) -> Verdict:
    flags = flags_for(m, rules)
    verdict = verdict_for(m.lufs, rules)
    if verdict == TURN_DOWN:
        gain = round(turn_down_gain(m, rules), 2)
        return Verdict(TURN_DOWN, gain, flags, fixed_by_turn_down(m, flags))
    if verdict == BRING_UP:
        return Verdict(BRING_UP, round(bring_up_aim(rules) - m.lufs, 2), flags)
    return Verdict(verdict, 0.0, flags)


def fixed_by_turn_down(m: Measurement, flags: list[str]) -> list[str]:
    """A loud MP3 "clipped" once decoded is turned down, not sent to re-download (owner, 2026-12-19). Its samples over
    0 dBFS are in the file intact, only the decoder's output goes past full scale; mp3gain lowers every frame's gain,
    nothing re-encoded, so they come back under: Planetary Assault Systems – Gruve (Bandcamp) 32,807 overs a minute
    → 0 at −3 dB, Saeed & Palash – Losing Control 6,006 → 0.4 at −1.5 dB. It can't make the file worse, and the new
    measure still shows "clipped" if it stays. A WAV's overs are cut in the file: nothing brings them back."""
    return [CLIPPED] if CLIPPED in flags and m.codec == "mp3" else []


def turn_down_aim(dense: bool, rules: Rules) -> float:
    """Where a turned-down track ends: the target, or the top of the range for a dense master."""
    return rules.target_lufs + (rules.tolerance_lu if dense else 0)


def recipe(verdict: str, dense: bool, rules: Rules) -> dict:
    """What a mastering was made with, kept in the file's tag, so a change of settings can be told from the file alone.
    Only what this verdict used: a bring-up the aim and the limiting budget, a turn-down the aim."""
    if verdict == BRING_UP:
        return {"aim": bring_up_aim(rules), "budget": rules.limit_budget_db}
    return {"aim": turn_down_aim(dense, rules), "dense": dense}


def is_stale(info: dict, rules: Rules) -> bool:
    """A mastered track (its MASTERZ tag, `info`) the current settings would not have made the same way (owner, 2026-12-07).
    Asked of the original's loudness (`lufs_before`), as a new track would be:
    - another verdict (now in range, the other way, or turn-down switched off): stale;
    - the same verdict made with another aim or budget: stale only if the track now sits outside the range, so a
      target moved a little around a track already in range doesn't send it back;
    - an old tag without a recipe: stale only if outside the range; one written by an add (it has `from`; adds wrote
      no recipe until 2026-12-14) never: its aim can't be told, and nothing was kept to make it again from."""
    mode, before, after = info.get("mode"), info.get("lufs_before"), info.get("lufs_after")
    if mode not in (BRING_UP, TURN_DOWN) or before is None or after is None:
        return False
    if verdict_for(before, rules) != mode:
        return True
    outside = abs(after - rules.target_lufs) > rules.tolerance_lu + 0.05
    if "aim" not in info:
        return outside and "from" not in info
    if mode == BRING_UP:
        changed = abs(info["aim"] - bring_up_aim(rules)) > 0.05 or abs(info.get("budget", rules.limit_budget_db) - rules.limit_budget_db) > 0.05
    else:
        changed = abs(info["aim"] - turn_down_aim(bool(info.get("dense")), rules)) > 0.05
    return changed and outside


def bring_up_aim(rules: Rules) -> float:
    """How loud a track brought up may get: the target, or less if the punch floor says so."""
    return min(rules.target_lufs, rules.ceiling_dbtp - rules.punch_floor_db)
