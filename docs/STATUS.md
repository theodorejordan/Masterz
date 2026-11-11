# Status

Last updated: 2026-11-10. Update this file whenever a step starts or ends, or a discussion is settled.

## Roadmap

| # | Step | Status |
|---|---|---|
| 1 | Scaffold (uv, CLI, tests) and docs | Done (2026-11-10) |
| 2 | Analysis only: measure crates, verdicts, re-download list, report | Done (2026-11-10) |
| 3 | Processing: limiter, mp3gain turn-down, in-place write with tags, backup/undo | Built (2026-11-11); Serato test with the owner to do |
| 4 | UI: crate browser (status + file quality per track), master, undo | To do |
| 5 | Before/after preview at equal loudness, polish, `v0.1.0` | To do |

## Next conversation: start here
1. **Serato test** (owner picks the crate): close Serato, `uv run masterz master "<crate>"` (lists the plan, asks
   before writing), reopen Serato: cues, beatgrid, play count, auto-gain. `uv run masterz undo "<crate>"` restores.
   Not checked yet in Serato: whether it re-reads tags of a changed file by itself, and the waveform overview
   (`Serato Overview` tag is kept, so its outline shows the old level until re-analysed).
2. Then step 4, the UI.
3. Open points: `RVA2:SeratoGain` (manual gain on 65 MP3s, left as is); FLAC and M4A not handled; the report and
   `master` run sequentially and use ~1 GB per track while processing (8 GB Mac: don't parallelise processing).
