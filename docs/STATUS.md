# Status

Last updated: 2026-11-11. Update this file whenever a step starts or ends, or a discussion is settled.

## Roadmap

| # | Step | Status |
|---|---|---|
| 1 | Scaffold (uv, CLI, tests) and docs | Done (2026-11-10) |
| 2 | Analysis only: measure crates, verdicts, re-download list, report | Done (2026-11-10) |
| 3 | Processing: limiter, mp3gain turn-down, in-place write with tags, backup/undo | Done (2026-11-11): Serato test passed |
| 4 | UI: crate browser (status + file quality per track), master, undo | Built (2026-11-11), owner to try |
| 5 | Before/after preview at equal loudness, polish, `v0.1.0` | To do |

## Next conversation: start here
1. **Serato test passed** (2026-11-11, crate "djing course", 11 tracks): cues, beatgrid, play count, crates all kept
   ("the glue with serato went perfect"). Owner's ears: Moodymann – Music People (brought up) good; Krisp – Sunlight
   (turned down 3 dB, lossless) sounds flat: its original master is already squashed, and quieter sounds flatter.
   Owner keeps −11 with turn-down. Lower target (−13, turn-down only) was offered and declined.
   Bring-ups gaining under 0.5 LU are now refused (Mousse T gained 0 and was re-encoded for nothing; still mastered).
2. **Step 4, the UI: built**. `cd web && npm install && npm run build` once, then `uv run masterz serve`.
   Owner to try it. Krisp was mastered with the old rule (−11.7); the dense-master rule would give −10.2:
   undo + master again it from the app if the owner wants.
3. Open points: `RVA2:SeratoGain` (manual gain on 65 MP3s, left as is); FLAC and M4A not handled; processing uses
   ~1 GB per track (8 GB Mac: one track at a time).
