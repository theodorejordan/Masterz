# Changelog

All notable changes. Versions follow [Semantic Versioning](https://semver.org/).

## v0.3.0 (2026-12-14)

Safer with Serato, faster mastering, a fresher look.

### Features

- **Serato open**: the app waits, then reads the library again.
- **Retagged tracks**: cues or crate moves don't re-measure a track.
- **Queue**: jobs wait their turn instead of being refused.
- **Several at once**: master 2 or more tracks together.
- **Renaming**: choose how added files are named.
- **Lossless downloads**: the original is kept, to redo and undo from.
- **One command**: `masterz` opens the app, rebuilt if needed.

### Interface

- **Side panel**: three tabs, the changelog folds.
- **Theme switch**: in the top bar.
- **Bigger text**: one pixel up, rows of 35 px.
- **Open row**: only its detail is tinted.

### Speed

- **One pass**: most tracks are made once, not twice.
- **Demo**: first visit after a wake-up in 7 s, not 72.

### Fixes

- Adding: only the picked file goes to the Trash; the dialog opens on the last folder.
- An added lossless track no longer reads "settings changed".

## v0.2.0 (2026-12-07)

Redesign on BeastUI and a hosted demo.

### Features

- **Progress per track**: the real step, on each row.
- **Settings changed**: tracks made with other settings come back.
- **Quality**: choose your format and minimum bitrate.
- **Hosted demo**: free tracks, one copy per visitor.
- **Welcome screen**: finds your Serato library.
- **Soulseek**: optional, off until you turn it on.
- **What's new**: shown once after an update.

### Interface

- **Table**: chevron, fixed columns, Undo on the row.
- **Open row**: player, Before / After, figures.
- **Settings**: one tab, saved at each change.

### Fixes

- A missing mp3gain is now said clearly.

## v0.1.0 (2026-11-11)

First release.

### Features

- **Analysis**: loudness, peaks and quality of each crate.
- **Rules**: target −11 LUFS ± 1, all editable.
- **Re-download list**: low bitrate, fake quality, clipped.
- **In place**: Serato's cues, loops and play count kept.
- **Backup and Undo**: the original is saved first.
- **Command line**: crates, report, master, undo, serve.

### Interface

- **The app**: crates, table, filters, guide.
- **Listening**: waveform, excerpt, Before / After.
