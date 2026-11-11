# Masterz

Master DJ tracks on your Mac so they all play at the same loudness, without killing their dynamics.
Already-mastered tracks are left alone, and Serato keeps its cues, beatgrids, play counts and crates.

> **Status:** `v0.1.0`, first release. See [`CHANGELOG.md`](CHANGELOG.md). See [`docs/STATUS.md`](docs/STATUS.md).

## Install

```sh
brew install uv ffmpeg mp3gain node
uv sync
cd web && npm install && npm run build && cd ..
```

## The app

```sh
uv run masterz serve      # opens http://127.0.0.1:8765
```

Pick a crate (a parent crate includes its subcrates), check the tracks, Master. Close Serato first.

## Command line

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
