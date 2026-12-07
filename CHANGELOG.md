# Changelog

All notable changes. Versions follow [Semantic Versioning](https://semver.org/).

## v0.2.0 (2026-12-07)

Redesign on BeastUI, a hosted demo, settings that explain themselves.

- **Progress per track**: a bar with the real step (decoding, limiting, encoding, measuring, checking timing, writing)
  on each row being mastered, instead of a veil over the crate. The rest of the list stays usable. Each track
  updates as it finishes. Failures arrive as notifications with the reason.
- **Settings changed**: the tag now keeps the recipe a track was mastered with. If you change the target, the limiting
  budget or turn-down, tracks that would now be treated differently read "Settings changed", count in To do, and
  Master makes them again from the original (backup), never on top of the mastered file. A target moved a little
  around a track already in range sends nothing back.
- **Settings**: one tab (appearance, mastering, quality), saved at each change, with the recommended value in every
  hint. **Quality is yours to define**: the format you aim for (MP3 320k, AIFF, WAV) and the bitrate under which a
  file is flagged for re-download.
- **Table**: chevron on each track, fixed Status and File columns, Undo on the row, a quieter "also in" tag, and an
  open row with the player, Before / After, Master and Undo, and the figures the row doesn't show.
- **Soulseek is an option**, off until you turn it on in Settings > Folders. A missing mp3gain is said clearly.
- **Start**: a welcome screen that finds your Serato library (or choose the folder), a start page with states, and
  Folders as settings (Serato library, add folder, downloads, Soulseek). `masterz connect` does the same.
- **Hosted demo** (`MASTERZ_DEMO=1`): 24 free-licence tracks, one copy per visitor, reset after an hour. Add, Replace
  and Folders are shown greyed, with the reason.
- **What's new** after an update, and this changelog in the app (Settings panel).
- Replace still works on MP3 only; WAV and AIFF are planned.

## v0.1.0 (2026-11-11)

First release: master a Serato library from a local web app.

- **Analysis** of Serato crates (subcrates included): loudness (LUFS), true peak, punch, loudness range, file quality
  (format, bitrate, real bandwidth) with a measurement cache.
- **Rules**: target −11 LUFS ± 1. Quiet tracks brought up with at most 4.5 dB of limiting and a punch floor of 11 dB
  (up to −12); loud tracks turned down, losslessly for MP3 (mp3gain); dense masters only down to −10; tracks that
  wouldn't gain 0.5 LU left as is, with the reason. All editable in Settings.
- **Re-download list**: low bitrate (under 224k), fake quality (missing treble), clipped. Skipped by mastering.
- **In place, Serato data kept**: same path and name, every tag byte for byte (cues, loops, beatgrid, colours, play
  count), sample-exact timing (MP3 encoder delay handled), Serato's auto-gain corrected. Checked in Serato.
  Originals in `~/Masterz Backup`, Undo. Nothing written while Serato is open.
- **The app** (`uv run masterz serve`): crate tree, track table with quality tags, loudness line, statuses, filters
  with counts, sorting, select all, Master / Undo with a progress card, "How to read" guide.
- **Listening**: waveform under each track, 45 s excerpt of its busiest part, click to move it, pinch to zoom,
  Before / After on mastered tracks.
- **Command line**: `masterz crates`, `report`, `master`, `undo`, `serve`.
- About 10 s per track in the app (2 at a time).
