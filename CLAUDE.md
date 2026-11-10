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
```
Needs ffmpeg (`brew install ffmpeg`).

## Code map
- `src/masterz/serato.py`: reads Serato crates (tag format, paths). Read-only.
- `src/masterz/measure.py`: one ffmpeg pass per track: loudness, LRA, true/sample peak (ffmpeg `ebur128`), overs,
  treble cutoff (numpy FFT), quality label.
- `src/masterz/classify.py`: pure rules: verdict (mastered / auto / rework / keep dynamics), gain, estimated limiting,
  re-download flags. Thresholds in `Rules`.
- `src/masterz/report.py`: parallel measuring with a cache, Markdown + CSV report.
- `src/masterz/cli.py`: the `masterz` command.
