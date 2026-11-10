"""What to do with a measured track. Pure rules, values in `Rules` (docs/DECISIONS.md > Mastering rules)."""

from dataclasses import dataclass, field

from masterz.measure import Measurement

# Verdicts
MASTERED = "mastered"  # loud enough already: never touched
AUTO = "auto"  # gain + up to `auto_limit_db` of limiting, applied without asking
REWORK = "rework"  # needs more limiting: the owner chooses full target or keep dynamics
KEEP_DYNAMICS = "keep-dynamics"  # would need too much limiting: stops at `auto_limit_db`, stays quieter

# Flags: reasons to look for a better copy of the track (the re-download list)
LOW_BITRATE = "low-bitrate"
FAKE_QUALITY = "fake-quality"  # bitrate or WAV says high quality, the missing treble says otherwise (made from a worse file)
CLIPPED = "clipped"
SQUASHED = "squashed"  # very little room between peaks and average: little punch left (informational)
REDOWNLOAD_FLAGS = {LOW_BITRATE, FAKE_QUALITY, CLIPPED}


@dataclass(frozen=True)
class Rules:
    target_lufs: float = -9.0
    tolerance_lu: float = 1.0  # within target ± tolerance: left alone
    ceiling_dbtp: float = -1.0  # true peak of the finished file
    auto_limit_db: float = 3.0
    rework_limit_db: float = 6.0
    min_bitrate_kbps: int = 224  # 192k and below go to the re-download list
    min_cutoff_khz: float = 18.5  # a real 256-320k MP3 keeps content up to about 19-20 kHz
    max_overs_per_min: float = 5000.0  # about 0.1% of the samples above 0 dBFS once decoded
    min_plr: float = 7.0


@dataclass
class Verdict:
    verdict: str
    gain_db: float  # gain needed to reach the target (0 when untouched)
    limit_db: float  # estimated limiting needed to reach the target with peaks at the ceiling
    flags: list[str] = field(default_factory=list)

    @property
    def redownload(self) -> bool:
        return any(f in REDOWNLOAD_FLAGS for f in self.flags)


def classify(m: Measurement, rules: Rules = Rules()) -> Verdict:
    flags = []
    if m.bitrate_kbps is not None and m.bitrate_kbps < rules.min_bitrate_kbps:
        flags.append(LOW_BITRATE)
    elif m.cutoff_khz < rules.min_cutoff_khz:
        flags.append(FAKE_QUALITY)
    if m.overs_per_min > rules.max_overs_per_min:
        flags.append(CLIPPED)
    if m.plr < rules.min_plr:
        flags.append(SQUASHED)

    if m.lufs >= rules.target_lufs - rules.tolerance_lu:
        return Verdict(MASTERED, 0.0, 0.0, flags)

    gain = rules.target_lufs - m.lufs
    limit = max(0.0, m.true_peak + gain - rules.ceiling_dbtp)
    if limit <= rules.auto_limit_db:
        verdict = AUTO
    elif limit <= rules.rework_limit_db:
        verdict = REWORK
    else:
        verdict = KEEP_DYNAMICS
    return Verdict(verdict, round(gain, 1), round(limit, 1), flags)
