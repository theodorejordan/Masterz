# Masterz

Master your DJ tracks on your Mac so they all play at the same loudness, without crushing their dynamics.
Tracks that are already mastered are left alone, and Serato keeps its cues, beatgrids, play counts and crates.

**Try it in your browser:** https://masterz-demo.fly.dev (free-licence tracks, nothing to install).

![Masterz: measure a crate, master it, listen Before / After, spot files worth re-downloading](docs/media/tour.webp)

> **Status:** `v0.3.0`. See [`CHANGELOG.md`](CHANGELOG.md).

## Why

Tracks bought, ripped and downloaded over the years come in at very different levels: in a set you ride the gain
on every transition, and loud ones clip the mixer. Normalising them all down to the quietest one is safe but flat;
pushing them all up with a limiter kills the punch. Masterz does neither blindly:

- it **measures** each track (loudness in LUFS, true peak, dynamics) and gives a verdict: in range, bring up,
  turn down, or already loud;
- quiet tracks are **brought up** with a true-peak limiter, only as far as their dynamics allow;
- loud MP3s are **turned down** with mp3gain, without re-encoding;
- tracks in range are **never touched**, and nothing is re-encoded twice.

## What it keeps

- **Serato data**: cues, loops, beatgrids, play counts and crates. Same file, same name, same place, sample-exact timing.
- **Your originals**: every changed file is backed up to `~/Masterz Backup` first, and Undo puts it back.
- **Your music stays on your Mac**: analysis is read-only and nothing is uploaded.

It also flags tracks worth re-downloading: low bitrate, fake 320k (a 128k file re-encoded), clipped masters.

How it decides, in detail: [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Install

macOS with [Homebrew](https://brew.sh). In Terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/theodorejordan/Masterz/main/install.sh | bash
```

Then start it with `masterz`: the app opens at http://127.0.0.1:8765. Run the same line again to update.

The script installs uv, ffmpeg, mp3gain and node with Homebrew, puts the code in `~/Masterz` (or `$MASTERZ_DIR`),
builds the app and adds a `masterz` command in `~/.local/bin`. It is short:
[read it](install.sh) before running it.

<details>
<summary>By hand</summary>

```sh
brew install uv ffmpeg mp3gain node
git clone https://github.com/theodorejordan/Masterz.git && cd Masterz
uv sync
uv run masterz
```
</details>

## Use

1. On first launch, connect your Serato library (Masterz finds it).
2. Pick a crate (a parent crate includes its subcrates) and check the verdicts. Open a row to listen Before / After.
3. **Close Serato**, then Master.

### Command line

```sh
masterz connect                        # connect your Serato library (the app's first screen does the same)
masterz crates                         # your Serato crates
masterz report "my crate"              # analyse crates → reports/<crate>.md and .csv
masterz master "my crate"              # master in place (close Serato first; asks before writing)
masterz undo "my crate"                # put the originals back
```

## Development

```sh
uv run pytest
cd web && npm run dev    # frontend on :5173, with `uv run masterz serve` running for the API
```

The interface is built on [BeastUI](https://github.com/theodorejordan/BeastUI).

## Licence

[MIT](LICENSE). The demo's tracks keep their own Creative Commons licences, credited in the demo's About.
