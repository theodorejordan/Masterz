# Status

Last updated: 2026-11-10. Update this file whenever a step starts or ends, or a discussion is settled.

## Roadmap

| # | Step | Status |
|---|---|---|
| 1 | Scaffold (uv, CLI, tests) and docs | Done (2026-11-10) |
| 2 | Analysis only: measure crates, verdicts, re-download list, report | Built (2026-11-10), owner to review the report |
| 3 | Processing: limiter, in-place write with tags, backup/undo, checked in Serato (cues don't move) | To do |
| 4 | UI: crate browser (verdict + file quality per track), apply, undo | To do |
| 5 | Before/after preview at equal loudness, polish, `v0.1.0` | To do |

## Next conversation: start here
1. Step 2 report on the 2027 crates: `uv run masterz report 2027 "2027 reste"` → `reports/2027 + 2027 reste.md`
   (200 tracks: 81 mastered, 14 auto, 89 rework, 16 keep dynamics; 38 on the re-download list).
   Waiting for the owner's review: do the verdicts match their ears? Thresholds are in `classify.py` > `Rules`.
2. Limiting amounts are estimates from the decoded true peak (MP3 overshoot inflates them): step 3's real limiter
   will give real numbers, probably lower.
3. Then step 3 (processing). First check: one track mastered in place, opened in Serato, cues and play count intact.
