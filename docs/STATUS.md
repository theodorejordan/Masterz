# Status

Last updated: 2026-11-13. Update this file whenever a step starts or ends, or a discussion is settled.

## Roadmap

| # | Step | Status |
|---|---|---|
| 1 | Scaffold (uv, CLI, tests) and docs | Done (2026-11-10) |
| 2 | Analysis only: measure crates, verdicts, re-download list, report | Done (2026-11-10) |
| 3 | Processing: limiter, mp3gain turn-down, in-place write with tags, backup/undo | Done (2026-11-11): Serato test passed |
| 4 | UI: crate browser, guide, sorting, punch floor, listening (Before/After) | Done (2026-11-11) |
| 5 | Polish, `v0.1.0` | Done (2026-11-11): `v0.1.0` released |
| 6 | Next features: replace a track by a better copy (MP3 done, Serato test passed; WAV/AIFF next) | In progress |

## Next conversation: start here
1. **`v0.1.0` released** (2026-11-11). Since then: Ready filter, target settings in a side panel, wordmark → start page.
2. **In progress: replace a track by a better copy, keeping its Serato data** (docs/DECISIONS.md > Replace).
   - Step 1, MP3 (2026-11-13): built and tested (`src/masterz/replace.py`, Replace button + drop zone in the app).
     **Serato test passed (2026-11-14)** on Finnebassen – Baby (Ron Basejam Remix): 192k fake → real 320k, shifted
     104 ms then mastered −16.7 → −15.1; in Serato the cue and beatgrid sit right, 41 plays, date added and crates
     kept, the length (08:08.12) and bitrate (320 kbps) shown are the new file's: Serato re-read it.
   - Step 2: WAV/AIFF (the new copy written as a real WAV/AIFF at the old path).
3. **Owner's ideas (2026-11-13), built**: the crates a track is in ("3 crates" next to the name, list on hover, a click
   opens one); crate tree sorted A–Z or recent (switch above the tree).
4. Other proposals, after the owner's own ideas:
   - Rekordbox / USB / CDJ check of mastered tracks;
   - FLAC and M4A support (16 + 5 tracks);
   - Serato manual gain (`RVA2:SeratoGain`, 65 MP3s) reset on tracks brought up;
   - whole-library run overnight, crate by crate, with a morning summary;
   - library dashboard: loudness spread, quality, re-download list across all crates.
5. Open points: Serato's overview waveform may show the old level until re-analysed (cosmetic).
