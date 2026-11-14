# Masterz

Local web app that masters the owner's DJ tracks (Serato → Rekordbox → USB): same loudness across the library,
dynamics kept, already-mastered tracks untouched, Serato data (cues, play count, crates) kept. Private repo.

## Start of every conversation
Read these before doing anything, so the owner never has to re-explain the project:
1. `docs/STATUS.md`: where we are in the roadmap, what's next. **Start here.**
2. `docs/DECISIONS.md`: Serato handling, mastering rules, formats, stack, and why.

Keep them up to date: when a decision is made or a step ends, update the right file in the same change.

## Working with the owner
- Communicate in English (even if the owner writes in French).
- Discuss every design decision before implementing it. Present options with pros/cons and a recommendation; challenge bad ideas.
- Plan before coding and get approval. Explain audio concepts simply and link sources.
- Never commit or push without the owner's explicit go-ahead for that specific change. No AI attribution in commits.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/); releases are tagged with [SemVer](https://semver.org/).

## Safety with the music library
- The owner's music and Serato folder (`~/Music/_Serato_`) are real data. Analysis is read-only.
- Never write to a music file outside the in-place mastering flow (backup first, Serato closed). Never touch Serato's database or crates.
- Music files and `reports/` are git-ignored: never commit them.

## Commands
```sh
uv sync
uv run pytest
uv run masterz crates                      # Serato crates with track counts
uv run masterz report 2027 "2027 reste"    # measure crates (subcrates included) → reports/<name>.md and .csv
uv run masterz master "<crate>"            # master in place (asks first; Serato must be closed)
uv run masterz undo "<crate>"              # restore the originals from ~/Masterz Backup
uv run masterz serve                       # the app on http://127.0.0.1:8765 (needs web/dist: cd web && npm run build)
cd web && npm run dev                      # frontend dev server on :5173, API proxied to serve on :8765
```
Needs ffmpeg and mp3gain (`brew install ffmpeg mp3gain`).

## Code map
- `src/masterz/serato.py`: reads Serato crates (tag format, paths). Read-only.
- `src/masterz/measure.py`: one ffmpeg pass per track: loudness, LRA, true/sample peak (ffmpeg `ebur128`), overs,
  treble cutoff (numpy FFT), quality label.
- `src/masterz/classify.py`: pure rules: verdict (in range / bring up / turn down / loud), planned gain,
  re-download flags. Thresholds in `Rules`.
- `src/masterz/limiter.py`: true-peak limiter (numpy), no added delay.
- `src/masterz/audio_io.py`: decode/encode with sample-exact MP3 timing, WAV/AIFF audio chunk replacement.
- `src/masterz/tags.py`: byte-level ID3 edits (MASTERZ tag, Serato auto-gain), frame snapshots for checks.
- `src/masterz/master.py`: one track in place: process, checks, backup, replace; undo.
- `src/masterz/replace.py`: replace a track's audio by a better copy: same-track and timing check, old tag kept,
  backup in `~/Masterz Backup/Replaced`, undo one step at a time.
- `src/masterz/report.py`: parallel measuring with a cache, Markdown + CSV report.
- `src/masterz/cli.py`: the `masterz` command.
- `src/masterz/server.py`: the app's API (crates, tracks, one background job at a time, settings) + serves `web/dist`.
- `web/src/`: the app (Preact + TS). `api.ts` (types, calls, `statusOf`), `App.tsx` (layout, toolbar, job bar,
  settings), `CrateTree.tsx`, `Tracks.tsx` (table, loudness line, tags), `Replace.tsx` (drop zone), `styles.css` (AttaqueDéfense's look).
