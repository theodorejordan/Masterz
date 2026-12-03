# Status

Last updated: 2026-12-03. Update this file whenever a step starts or ends, or a discussion is settled.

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
| 9 | Installable by others: paths as settings, first-launch setup, README, licence, history check, repo public | Planned (2026-12-02), after step 8 |
| 10 | Public demo on Fly.io: demo crate + drop a track, same code in a demo mode | Planned (2026-12-02), after step 9 |
| 11 | Optional: short video and case study for the resume | Planned (2026-12-02) |

## Next conversation: start here
00. **Redesign on BeastUI: mockups done (2026-11-27), migration next.** Decisions and mockup link in
   docs/DECISIONS.md > Redesign on BeastUI. Waveform already at 10,000 points. Migration plan, one screen and one
   commit at a time (plan it with the owner before coding):
   1. **Done (2026-12-02)**: `@beastui/css` and `@beastui/preact` **0.1.3** (exact; **0.1.4 on 2026-12-03**: larger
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
      (local until BeastUI #10 and #12). The old table's CSS is gone from `styles.css`.
   4. **Done (2026-12-03)**: player. Play, Before / After (segmented) and the link on BeastUI's controls; the
      waveform stays ours (`mz-wave*` in `app.css`, BeastUI's colours). The old `.player` CSS is gone.
   5. **Done (2026-12-03)**: veil. BeastUI's `<Veil>` wraps the crate (job, opening, analysing share one card with
      `<Progress>`); the job bar at the foot uses `<Progress>` too.
   6. **Done (2026-12-03)**: Replace and Add. Secondary buttons (Master stays the only filled one), `b-tag` quality
      tags, the drop zone and the check (`mz-drop`, `mz-verdict*`, `mz-add*`) on BeastUI's tokens.
   7. Home page: needs new API data (library-wide figures, loudness spread, quality, play counts from Serato's
      `SERATO_PLAYCOUNT`, progress by crate).
   8. **Half done (2026-12-03)**: `styles.css` is gone (fonts moved to `main.tsx`, the rest in `app.css`).
      **To do**: look at every screen in the browser, light and dark (not checked by eye: no `uv` in the
      assistant's shell), before/after screenshots for BeastUI's case study, release `v0.2.0` (version bump).
      Then the home page (7), planned as `v0.3.0` (owner, 2026-12-03).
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
