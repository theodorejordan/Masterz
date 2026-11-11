# Changelog

All notable changes. Versions follow [Semantic Versioning](https://semver.org/).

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
