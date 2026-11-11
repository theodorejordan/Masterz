# Status

Last updated: 2026-11-11. Update this file whenever a step starts or ends, or a discussion is settled.

## Roadmap

| # | Step | Status |
|---|---|---|
| 1 | Scaffold (uv, CLI, tests) and docs | Done (2026-11-10) |
| 2 | Analysis only: measure crates, verdicts, re-download list, report | Done (2026-11-10) |
| 3 | Processing: limiter, mp3gain turn-down, in-place write with tags, backup/undo | Done (2026-11-11): Serato test passed |
| 4 | UI: crate browser, guide, sorting, punch floor, listening (Before/After) | Done (2026-11-11) |
| 5 | Polish, `v0.1.0` | Done (2026-11-11): `v0.1.0` released |
| 6 | Next features: to discuss (owner has ideas; proposals below) | To do |

## Next conversation: start here
1. **`v0.1.0` released** (2026-11-11). Owner: "it works really well". Serato test passed on "djing course".
2. **Next: discuss features.** The owner has ideas of their own: ask for them first. Proposals made on 2026-11-11:
   - replace a re-download track by a better copy while keeping its Serato data (tags + timing check);
   - Rekordbox / USB / CDJ check of mastered tracks;
   - FLAC and M4A support (16 + 5 tracks);
   - Serato manual gain (`RVA2:SeratoGain`, 65 MP3s) reset on tracks brought up;
   - whole-library run overnight, crate by crate, with a morning summary;
   - library dashboard: loudness spread, quality, re-download list across all crates.
3. Open points: Serato's overview waveform may show the old level until re-analysed (cosmetic).
