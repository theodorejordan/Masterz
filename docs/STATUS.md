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
2. **Next feature, agreed (2026-11-11): replace a track by a better copy, keeping its Serato data.**
   For tracks on the re-download list. The owner picks the new file (any name, maybe another format); Masterz:
   - checks it is the same track and lines up in time with the old one (cross-correlation, like the timing check),
     so cues, loops and the beatgrid stay right; refuses and says by how much it's off otherwise
     (later maybe: shift the audio to line it up);
   - writes the new audio at the old path, same name, with every tag of the old file (cues, play count, crates stay
     linked); backup of the old file, Undo; then measures and masters it like any other track;
   - to discuss first: a new file in another format (e.g. WAV for an old MP3 path: the extension can't change
     without breaking Serato's link, so encode to the old format?), and where the new files come from (a picker,
     a drop zone, a "Downloads" folder match by name).
   Then the other proposals, after the owner's own ideas:
   - Rekordbox / USB / CDJ check of mastered tracks;
   - FLAC and M4A support (16 + 5 tracks);
   - Serato manual gain (`RVA2:SeratoGain`, 65 MP3s) reset on tracks brought up;
   - whole-library run overnight, crate by crate, with a morning summary;
   - library dashboard: loudness spread, quality, re-download list across all crates.
3. Open points: Serato's overview waveform may show the old level until re-analysed (cosmetic).
