# Masterz

Master DJ tracks on your Mac so they all play at the same loudness, without killing their dynamics.
Already-mastered tracks are left alone, and Serato keeps its cues, beatgrids, play counts and crates.

> **Status:** step 3 of 5: mastering works from the command line; the app comes next. See [`docs/STATUS.md`](docs/STATUS.md).

## Install

```sh
brew install uv ffmpeg mp3gain
uv sync
```

## Usage

```sh
uv run masterz crates                     # your Serato crates
uv run masterz report 2027 "2027 reste"   # analyse crates (subcrates included)
uv run masterz master "my crate"          # master in place (close Serato first; asks before writing)
uv run masterz undo "my crate"            # put the originals back (kept in ~/Masterz Backup)
```

The report goes to `reports/<crates>.md` (and `.csv`). For each track: loudness (LUFS), true peak, dynamics,
file quality, what Masterz would do, and the list of tracks worth re-downloading (low bitrate, fake 320k, clipped).

How it decides: [`docs/DECISIONS.md`](docs/DECISIONS.md) > Mastering rules.

## Development

```sh
uv run pytest
```
