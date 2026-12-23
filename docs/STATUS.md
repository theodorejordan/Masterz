# Status

Last updated: 2026-12-23 (open row redone; step 9 done, home dashboard next; `v0.3.0` released and the demo deployed; Serato open blocks the app, closed reads the library again; a track Serato only retagged isn't measured again; jobs queue up; adding fixes: no veil, the file only to the Trash, the dialog opens on the last folder, measured once; a lossless download's original is kept; step 9 started 2026-12-10, MIT licence, install.sh, README rewritten, history rewritten to the noreply email 2026-12-18). Update this file whenever a step starts or ends, or a discussion is settled.
Details of every decision live in `docs/DECISIONS.md`; this file only says where we are and what is next.

## Roadmap

| # | Step | Status |
|---|---|---|
| 1 | Scaffold (uv, CLI, tests) and docs | Done (2026-11-10) |
| 2 | Analysis only: measure crates, verdicts, re-download list, report | Done (2026-11-10) |
| 3 | Processing: limiter, mp3gain turn-down, in-place write with tags, backup/undo | Done (2026-11-11): Serato test passed |
| 4 | UI: crate browser, guide, sorting, punch floor, listening (Before/After) | Done (2026-11-11) |
| 5 | Polish, `v0.1.0` | Done (2026-11-11) |
| 6 | Replace a track by a better copy (MP3) | Done (2026-11-14): Serato test passed |
| 7 | Add a downloaded track to a crate | Done (2026-11-19): Serato test passed |
| 8 | Redesign on BeastUI `tool`, screen review, `v0.2.0` | Done (2026-12-07): `v0.2.0` tagged and pushed |
| 8b | `v0.3.0`: Serato gate, job queue, several at once, lossless original kept, one-pass limiter, panel in tabs | Done (2026-12-14): tagged, pushed, GitHub release, demo deployed |
| 9 | Installable by others: README with screenshots, licence, git history check, repo public, "Download on GitHub" link | Done (2026-12-22): licence, `install.sh`, README and history check done; repo public (2026-12-21), link in the demo's welcome dialog, `install.sh` tested through `curl` (install and update), demo redeployed. Left for the owner: delete `~/Documents/GitHub/Masterz-backup-before-rewrite.git` |
| 10 | Public demo on Fly.io | Phase 1 live (2026-12-07), https://masterz-demo.fly.dev. **Phase 2 (drop a track) dropped** (owner, 2026-12-07): Add, Replace and Folders stay visible in the demo, greyed, each with a tooltip saying what it does |
| 11 | Optional: short video and case study for the resume | Planned |

## Workflow
Since 2026-12-21: branch + draft PR, squash merge, ruleset on `main` requiring the `checks` CI job, GitHub release from a
tag. How it works: `CLAUDE.md` > Git workflow, CI and release; why: `docs/DECISIONS.md`. The repo goes public with it.

## What's next
The roadmap lives in GitHub Issues: https://github.com/theodorejordan/Masterz/issues
Labels `now` (being worked on), `next` (queue, no Serato test needed), `later` (parked); `serato-test` (writes to Serato
data), `rekordbox`, `beastui` (system change), `polish` (quick visual detail). Versions are decided at release time.
Issues say what and why in short; the full reasoning stays in `docs/DECISIONS.md`.

Demo: live at https://masterz-demo.fly.dev (last deployed from `main`, 2026-12-22, up to #34: crate subtitles, tags popover, readable failures).

## Open points
- 2026-12-23, "#" column, no more chevron on the rows, the open row's spacing, Before/After sliding (branch
  `feat/track-index`): merged without the Serato check (owner). Still to do: compare one crate's "#" order with Serato.
- 2026-12-23, the open row redone (#4): the hosted demo needs `masterz demo build` (its waveforms are made at build
  time, in the new three-band format) and a redeploy, together. #19 (WAV/AIFF Replace) also touches `Replace.tsx` and
  `Tracks.tsx`: to bring up to date after this one.
- 2026-12-14, built and released in `v0.3.0` without a Serato test (owner), still to try with Serato: open Serato with the app open (dialog, a mastering job stops), close it
  ("Reading the library again", then the app comes back); move a track between crates, then quit Serato: not
  measured again. "Left as is" decisions are still keyed by the file's date (a retagged track can be tried again).
- 2026-12-12: the owner's app showed no crates: no library connected since folders became settings (2026-12-03), and
  `serve` was serving a build from 2026-12-02 without the welcome screen. Fixed by the auto-rebuild; the library is
  still confirmed by the user once (kept), then loads at once. Later, in Settings: options to reload (rescan the
  library, re-read crates, re-measure).
- Step 9, install: `install.sh` (owner, 2026-12-17), replacing the earlier idea of `uvx` from GitHub. `uvx` would only
  save node and the clone (ffmpeg and mp3gain need brew anyway) and would need the screens shipped in the package and the
  settings moved out of `reports/`. Possible later, with a release that has the screens prebuilt.
- 2026-12-22, not tried with Serato: added tracks stay to do, and one to convert stays out of Serato until Master or "Keep as"; an AIFF made by Masterz shows its title and artist in Serato.
- To try by hand: a WAV/FLAC add; a Replace from Soulseek; "Repair and replace" on Basement Jaxx – Fly Life, then check
  the cues in Serato; the Mac's folder dialog (Settings > Folders > Choose the folder).
- Replace still encodes twice when the new copy needs both lining up and mastering.
- Replace for WAV/AIFF: future feature (needs a Serato test).
- The whole library isn't measured yet ("analyse all").
- Serato's overview waveform may show the old level until re-analysed (cosmetic).
- Speed (2026-12-14, measured on 6 bring-ups): 2 at a time 145 s, 3 at a time 109 s but +4.2 GB and heavy swapping
  on the 8 GB Mac: default stays 2 (Settings > tracks mastered at once). Limiter ceiling now −1.7 (owner, 2026-12-14): 7 of 8 bring-ups were made twice at −1.3. Also open: adding several files one after the other, not 2 at a time.
- Done 2026-12-14: a lossless download's original is kept (redo, undo, Before/After from it). Humble B Flat – Sweet
  Sweetness was added before: its FLAC is in the Trash; it can be attached if the owner puts it back in Downloads.
- **Rekordbox support**: future feature, researched 2026-12-03, not built: `docs/REKORDBOX.md` (goal, findings, test plan).
- Ideas, not planned: FLAC and M4A, Serato manual gain reset, an overnight
  whole-library run, Rekordbox/USB check.
- BeastUI issues open: #6, #11, #12, #20–#24 (system changes built locally meanwhile).
