# Status

Last updated: 2026-12-07. Update this file whenever a step starts or ends, or a discussion is settled.

## Roadmap

| # | Step | Status |
|---|---|---|
| 1 | Scaffold (uv, CLI, tests) and docs | Done (2026-11-10) |
| 2 | Analysis only: measure crates, verdicts, re-download list, report | Done (2026-11-10) |
| 3 | Processing: limiter, mp3gain turn-down, in-place write with tags, backup/undo | Done (2026-11-11): Serato test passed |
| 4 | UI: crate browser, guide, sorting, punch floor, listening (Before/After) | Done (2026-11-11) |
| 5 | Polish, `v0.1.0` | Done (2026-11-11): `v0.1.0` released |
| 6 | Next features: replace a track by a better copy (MP3 done, Serato test passed) | Done (2026-11-14) |
| 7 | Add a downloaded track to a crate (check, name, caps, format, master, into the crate) | Done (2026-11-19): Serato test passed |
| 8 | Redesign on BeastUI `tool` (mockups, then migration screen by screen) | In progress: mockups done (2026-11-27), migration steps 1–6 done, `styles.css` removed (2026-12-03) |
| 9 | Installable by others: paths as settings, first-launch setup, README, licence, history check, repo public | Planned (2026-12-02), after step 8; paths as settings + first-launch screen built early (2026-12-03) |
| 10 | Public demo on Fly.io: demo crate + drop a track, same code in a demo mode | In progress: phase 1 deployed 2026-12-07 (v0.2.0), https://masterz-demo-calm-canyon-3160.fly.dev, one machine; "Try the demo" link in the local app, then phase 2 (drop a track) to do |
| 11 | Optional: short video and case study for the resume | Planned (2026-12-02) |

## Next conversation: start here
0000. **Screen review before `v0.2.0` (2026-12-07)**, docs/DECISIONS.md > Screen review. Lot 1 built, not committed,
   checked with Playwright in the demo (screenshots, progress, notifications, Undo): a bar with real steps on the rows
   being mastered (no veil), failures as notifications, chevron, fixed status and file columns, Undo on the row,
   Master/Undo in the open row, quieter other-crates tag, open row (option A, edge to edge), Soulseek as an option
   (**owner: turn it on in Settings > Folders**), mp3gain missing said clearly; demo tracks replaced (24: 9 bring up,
   8 turn down, 4 in range, 3 re-download; `demo/source` updated locally, `masterz demo build` done). Then owner's
   look, commit, lot 2 (demo), `v0.2.0`. Later the same day: settings autosave, rows update one by one, greyed rows
   during a job, open-row animation, BeastUI #20–#24 opened. Then: Settings > Quality built (format you aim for, flag
   files below), recommended values in every hint, guide examples follow the target, closing animation, waveform
   skeleton, file column 176 px (kept, owner). Replace is still MP3 only: **future feature** to extend it to WAV/AIFF (owner,
   2026-12-07); until then lot 2 greys it out with the reason.
   Lot 2 built (2026-12-07, not committed): demo modal, greyed Add/Replace/Folders with the reason, What's new modal and
   Changelog tab, v0.2.0 changelog entry (`Dockerfile` and `.dockerignore` now carry CHANGELOG.md). Version bumped to 0.2.0
   (2026-12-07; owner's look done, adjustments later). Left: tag `v0.2.0`, `fly deploy`, step 9. Commits 1–4 of the lot-1 split are done (a951dfd…).
   Then (2026-12-07, built): mastered tracks whose settings changed show **"Settings changed"**, count in
   To do and are made again from the original by Master (`is_stale`, `redo_one`); one **Settings** tab (appearance,
   mastering, quality), 4 tabs; the chosen format says what it does to a download. Tests pass; checked in the demo.
000a. **Demo on Fly.io, phase 1 built (2026-12-04)**, docs/DECISIONS.md > Demo, phase 1. One folder per visitor
   (`workdir.py`, `demo.py`), demo mode in the app (`MASTERZ_DEMO=1`), `Dockerfile`, `fly.toml`, tests in
   `tests/test_demo.py`. **To do**: check the screens by eye (step 8) and release `v0.2.0`, then
   `uv run masterz demo build` and `fly launch --no-deploy` / `fly deploy` by the owner; then wire "Try the demo" in
   the local app to the site's URL; then phase 2 (drop a track).
00. **Redesign on BeastUI: mockups done (2026-11-27), migration next.** Decisions and mockup link in
   docs/DECISIONS.md > Redesign on BeastUI. Waveform already at 10,000 points. Migration plan, one screen and one
   commit at a time (plan it with the owner before coding):
   1. **Done (2026-12-02)**: `@beastui/css` and `@beastui/preact` **0.1.3** (exact; **0.1.4 on 2026-12-03**, **0.1.5 on 2026-12-07**: small segmented control and clickable tag replace the local ones; larger
      type scale, tool body 13 → 14 px, smallest sizes 12/13 px; build passes, screens not yet checked by eye), `@fontsource/ibm-plex-mono`,
      `beastui.css` imported before `styles.css`, `data-theme="tool" data-mode="light"` on `<html>`. No theme file
      (plain `tool`). Nothing changes on screen but the focus rings.
   2. **Done (2026-12-02)**: shell. Top bar (wordmark, Serato state, panel button), crate tree on BeastUI's `b-tree`
      classes with the analysis line kept, analysis and "analyse all" at the foot of the sidebar, side panel
      (`Panel.tsx`: mastering with Save, appearance, how to read, about); crates browsable during a job. `styles.css`'s colours are
      BeastUI's tokens, so the whole app follows light / dark.
   3. **Done (2026-12-02)**: crate. Title, filters (segmented), select all / clear, add tracks, undo, master;
      `b-table` with BeastUI's sort and checkboxes, `b-tag` tags (warn = yellow), status glyphs with the change in
      dB, the 88 px loudness line (−20 … −4), the other-crates tag with its "also in" list on hover or click
      (clickable tag from BeastUI 0.1.5, #10; the popover list is local until #12). The old table's CSS is gone from `styles.css`.
   4. **Done (2026-12-03)**: player. Play, Before / After (segmented) and the link on BeastUI's controls; the
      waveform stays ours (`mz-wave*` in `app.css`, BeastUI's colours). The old `.player` CSS is gone.
   5. **Done (2026-12-03)**: veil. BeastUI's `<Veil>` wraps the crate (job, opening, analysing share one card with
      `<Progress>`); the job bar at the foot uses `<Progress>` too.
   6. **Done (2026-12-03)**: Replace and Add. Secondary buttons (Master stays the only filled one), `b-tag` quality
      tags, the drop zone and the check (`mz-drop`, `mz-verdict*`, `mz-add*`) on BeastUI's tokens.
   7a. **Done (2026-12-03), committed**: welcome screen and start page with states (docs/DECISIONS.md > Welcome
      screen). Nothing is shown of the app until a Serato library is connected: purpose, then "Find my Serato library"
      (scan the usual places) or "Choose the folder…"; the result (found / not found) comes after. Then the start page
      (fresh / partial / ready / empty) and the sidebar read one state (`libraryState`). Settings gain a **Folders** tab:
      Serato library (scan, choose, change, disconnect), add folder, downloads, Soulseek, backups (shown, fixed).
      `masterz connect` does the same from the CLI. This pulls the folder part of step 9 forward (paths as settings).
      "Try the demo · soon" shown greyed (step 10 wires it). Checked by eye (dark and light) on fake libraries; the
      Mac's folder dialog (osascript `choose folder`) **not tried** in the browser: try it once.
      **To do by the owner**: restart `masterz serve`, click through the welcome once (your library is not connected
      by default), then set **Add folder** in Settings > Folders (it used to be fixed in code, no default any more).
   7. Home dashboard (the "ready" state grows into it, `v0.3.0`): needs new API data (library-wide figures, loudness spread, quality, play counts from Serato's
      `SERATO_PLAYCOUNT`, progress by crate).
   8. **Half done (2026-12-03)**: `styles.css` is gone (fonts moved to `main.tsx`, the rest in `app.css`).
      **To do**: look at every screen in the browser, light and dark (not checked by eye: no `uv` in the
      assistant's shell), before/after screenshots for BeastUI's case study, release `v0.2.0` (version bump).
      Then the home dashboard (7), planned as `v0.3.0` (owner, 2026-12-03).
   Rekordbox stays hidden. BeastUI issues #6–#12 track what's built locally meanwhile.
000. **After the redesign: showcase (steps 9–11, planned 2026-12-02)**, see docs/DECISIONS.md > Showcase. Step 9
   first: personal paths (`add.py:34` add folder, `add.py:343` Downloads/Soulseek, `serato.py:12`, backup folder)
   become settings with a first-launch setup; README with screenshots; licence; check the git history for anything
   personal (clean copy without history if needed, decided with the owner); then the repo goes public. Step 10:
   measure a track's real peak memory first, to size the Fly machine.
0. **Add tracks (2026-11-19)**, done, Serato test passed (docs/DECISIONS.md > Add a downloaded track): named
   "Artist - Title" from the tags, caps, MP3 320 / AIFF / WAV switch, one encode, download (and its Soulseek folder)
   to the Trash, crates reloaded when Serato changes them. **To try**: a WAV/FLAC add, and a Replace from Soulseek.
   Replace (2026-11-19): check reads quality first (old → new, verdict), then replace, then mastering; a copy at a
   slightly other speed is matched (**Serato test passed** on Drifters Inc. – Rubberfunk: 0.003%, cues in place).
   **Built 2026-11-20, committed 2026-12-02, still to test**: full timing diagnosis with repairs proposed in the
   panel (timing.py): try Replace on Basement Jaxx – Fly Life with powerboy's copy (3 holes, "Repair and
   replace"), then check the cues in Serato.
   Not done: Replace still encodes twice when the new copy needs both lining up and mastering.
1. **`v0.1.0` released** (2026-11-11). Since then: Ready filter, target settings in a side panel, wordmark → start page.
2. **In progress: replace a track by a better copy, keeping its Serato data** (docs/DECISIONS.md > Replace).
   - Step 1, MP3 (2026-11-13): built and tested (`src/masterz/replace.py`, Replace button + drop zone in the app).
     **Serato test passed (2026-11-14)** on Finnebassen – Baby (Ron Basejam Remix): 192k fake → real 320k, shifted
     104 ms then mastered −16.7 → −15.1; in Serato the cue and beatgrid sit right, 41 plays, date added and crates
     kept, the length (08:08.12) and bitrate (320 kbps) shown are the new file's: Serato re-read it.
   - WAV/AIFF: dropped (owner, 2026-11-14).
   Reaching the library from the work computer: **parked** (owner, 2026-11-27), redesign first.
3. **Owner's ideas (2026-11-13), built**: the crates a track is in ("3 crates" next to the name, list on hover, a click
   opens one); crate tree sorted A–Z or recent (switch above the tree).
   **Built 2026-11-14** (docs/DECISIONS.md > Opening a crate): analysis as one shared queue (crates opened and
   "analyse all" move forward together, a line under each crate), crates open behind a veil, a click on a track
   opens its player, one row height (36 px) for crates and tracks with labels on one line.
   - Not done: the "+1" and shorter quality labels if track names feel too cut; the whole library is not
     measured yet (906 tracks left on 2026-11-14): "analyse all".
4. Other proposals, after the owner's own ideas:
   - Rekordbox / USB / CDJ check of mastered tracks;
   - FLAC and M4A support (16 + 5 tracks);
   - Serato manual gain (`RVA2:SeratoGain`, 65 MP3s) reset on tracks brought up;
   - whole-library run overnight, crate by crate, with a morning summary;
   - library dashboard: loudness spread, quality, re-download list across all crates.
5. Open points: Serato's overview waveform may show the old level until re-analysed (cosmetic).
