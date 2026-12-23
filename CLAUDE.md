# Masterz

Local web app that masters the owner's DJ tracks (Serato → Rekordbox → USB): same loudness across the library,
dynamics kept, already-mastered tracks untouched, Serato data (cues, play count, crates) kept. Public repo, MIT.

## Start of every conversation
Read these before doing anything, so the owner never has to re-explain the project:
1. `docs/STATUS.md`: where we are in the roadmap, what's next. **Start here.**
2. `docs/DECISIONS.md`: Serato handling, mastering rules, formats, stack, and why.

Keep them up to date: when a decision is made or a step ends, update the right file in the same change.

## Working with the owner
- Reply in the owner's language: French if they write in French, English if they write in English.
- Discuss every design decision before implementing it. Present options with pros/cons and a recommendation; challenge bad ideas.
- Plan before coding and get approval. Explain audio concepts simply and link sources.
- Once a plan is approved, the agent runs the git side alone (owner, 2026-12-22): branch, commits, push, PR, CI, and the
  merge when `checks` is green. **Still ask first**: design decisions, Serato tests, releases, deploys, deletions.
  No AI attribution in commits.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/); releases are tagged with [SemVer](https://semver.org/).

## Git workflow, CI and release
Same setup as BeastUI (decision in `docs/DECISIONS.md` > Git workflow, CI and release).
- **Never on `main`.** Work on a branch `type/slug` (`feat/serato-open`, `fix/queue-order`, `ci/...`), open a **draft PR**.
  A ruleset on `main` requires a PR and a green `checks` job; no force-push, no deletion.
- **No go needed for commits, pushes and the merge** of approved work (see Working with the owner). A PR that lists
  something for the owner to check waits for that check before it is merged.
- **The PR title is the commit message** (squash merge, the only mode allowed, branch deleted after): Conventional
  Commits, and the PR number is added by GitHub. To merge: mark the PR ready and turn on auto-merge.
- **CI** (`.github/workflows/ci.yml`, job `checks`, every push): `uv run pytest`, then `npm run build` in `web/`
  (types + build). Locally, while iterating, run only the tests of what you touched (`uv run pytest tests/test_x.py`);
  the whole suite takes about 2 minutes and runs in CI on every push.
- **Release** (versions are decided at release time, never bumped without the owner's order), one small PR
  `chore: release vX.Y.Z`:
  1. `version` in `pyproject.toml` and `web/package.json` (and `uv lock` for `uv.lock`);
  2. the `## vX.Y.Z (date)` section of `CHANGELOG.md`, written for users, in the style of the previous ones;
  3. after the merge, tag the merge commit `vX.Y.Z` and push the tag: `release.yml` makes the GitHub release from the
     changelog section (and fails if `pyproject.toml` doesn't match the tag);
  4. deploy the demo (`fly deploy`) and update `docs/STATUS.md`.

## UI changes and BeastUI
The UI is moving to **BeastUI**, the owner's own UI system, kept in a separate repo: `../BeastUI`
(github.com/theodorejordan/BeastUI). Its brief and audit are in `../BeastUI/docs/ui-system/`.
Before any UI change, say **where it belongs** and **how big it is**:
- **System change**: how a shared piece looks or behaves (buttons, fields, focus, tooltips, side panels, progress,
  table styling, spacing, radius and type scales). Test: would AttaqueDéfense want the same change? If yes, it belongs
  in BeastUI.
- **Theme change**: this app's personality (colours, corner roundness, motion). It stays here, as token values, never
  by copying and editing a shared component.
- **App change**: one screen's layout, or a Masterz-only piece (LoudnessLine, the waveform excerpt, crate logic). It
  stays here.
- **Size**: a one-screen tweak, a pattern repeated across screens (likely system), or a new component (ask about
  BeastUI first). For the last two, raise it before coding.

Masterz is BeastUI's first app: it is planned to move in v0.1. Until then:
- make the change here, keep it small, and don't build shared components or a design system inside this repo;
- when it's a system change, say so and offer to log it as a BeastUI issue
  (`gh issue create -R theodorejordan/BeastUI`), asking before creating it.

Once migrated:
- system changes are made in BeastUI (add it to the session with `/add-dir ../BeastUI`, linked locally), then released;
- a local CSS override here is only a temporary escape hatch: commented, and logged as a BeastUI issue.

## Safety with the music library
- The owner's music and Serato folder (`~/Music/_Serato_`) are real data. Analysis is read-only.
- Never write to a music file outside the in-place mastering flow (backup first, Serato closed), or the add flow
  (a new file in the add folder). Never touch Serato's database. Crates: only append a new track at the end
  (backup first, Serato closed); never change or remove anything in them.
- Music files and `reports/` are git-ignored: never commit them.

## Commands
```sh
uv sync
uv run pytest
uv run masterz connect                     # connect the Serato library (or give its folder); the app's welcome screen does the same
uv run masterz crates                      # Serato crates with track counts
uv run masterz report "my crate" "other crate"  # measure crates (subcrates included) → reports/<name>.md and .csv
uv run masterz master "<crate>"            # master in place (asks first; Serato must be closed)
uv run masterz undo "<crate>"              # restore the originals from ~/Masterz Backup
uv run masterz                             # the app on http://127.0.0.1:8765 (= `masterz serve`; rebuilds web/dist first if web/src is newer)
cd web && npm run dev                      # frontend dev server on :5173, API proxied to serve on :8765
uv run masterz demo build                  # demo/tracks.json + demo/source → demo/library (the hosted demo's tracks)
MASTERZ_DEMO=1 uv run masterz serve        # the app in demo mode, as on Fly.io (one copy per browser session)
```
Needs ffmpeg and mp3gain (`brew install ffmpeg mp3gain`).

## Code map
- `.github/workflows/`: `ci.yml` (tests and web build), `release.yml` (GitHub release from a tag); `scripts/release-notes.sh`
  prints a version's changelog section and checks it against `pyproject.toml`.
- `src/masterz/folders.py`: where things are (settings in `reports/folders.json`): the connected Serato library, add folder,
  downloads, Soulseek. Nothing personal in code; no library until the user connects one.
- `src/masterz/serato.py`: reads Serato crates (tag format, paths), finds libraries (`scan`, `inspect`). Read-only.
- `src/masterz/measure.py`: one ffmpeg pass per track: loudness, LRA, true/sample peak (ffmpeg `ebur128`), overs,
  treble cutoff (numpy FFT), quality label; the player's waveform.
- `src/masterz/classify.py`: pure rules: verdict (in range / bring up / turn down / loud), planned gain,
  re-download flags. Thresholds in `Rules`.
- `src/masterz/limiter.py`: true-peak limiter (numpy), no added delay.
- `src/masterz/audio_io.py`: decode/encode with sample-exact MP3 timing, WAV/AIFF audio chunk replacement.
- `src/masterz/tags.py`: byte-level ID3 edits (MASTERZ tag, Serato auto-gain), frame snapshots for checks.
- `src/masterz/master.py`: one track in place: process, checks, backup, replace; undo.
- `src/masterz/replace.py`: replace a track's audio by a better copy: same-track and timing check, old tag kept,
  backup in `~/Masterz Backup/Replaced`, undo one step at a time.
- `src/masterz/add.py`: add a download to a crate: check, copy (FLAC/M4A → MP3 320k), title and artist in caps,
  master, append to the crate (waits for Serato to close).
- `src/masterz/report.py`: parallel measuring with a cache, Markdown + CSV report.
- `src/masterz/cli.py`: the `masterz` command (on its own: the app).
- `src/masterz/webbuild.py`: rebuilds `web/dist` before serving when it's missing or older than `web/src` (npm).
- `src/masterz/workdir.py`: where the app keeps its own files; in a demo session, inside the visitor's folder.
- `src/masterz/demo.py`: the hosted demo: sessions (one folder per visitor), middleware, building the demo library.
- `src/masterz/subtitles.py`: crate subtitles, Masterz's own text (`reports/subtitles.json`).
- `src/masterz/server.py`: the app's API (crates, tracks, one background job at a time, settings) + serves `web/dist`.
- `web/src/`: the app (Preact + TS). `api.ts` (types, calls, `statusOf`, `libraryState`), `App.tsx` (layout, toolbar, job bar,
  settings), `Welcome.tsx` + `LibraryFinder.tsx` (first screen: find the library), `Home.tsx` (start page), `Folders.tsx`
  (settings tab), `CrateTree.tsx`, `Subtitle.tsx` (a crate's subtitle, typed in place), `Tracks.tsx` (table, loudness line, tags), `Panel.tsx` (side panel: settings, how to read, changelog), `ThemeSwitch.tsx` (light/dark in the top bar), `Tour.tsx` (welcome modals, changelog), `SeratoGate.tsx` (the dialog while Serato is open, then reading the library again), `Player.tsx` + `RowParts.tsx` + `verdict.ts` (the open row: player, shared parts, its wording), `Replace.tsx` (drop zone, check), `Add.tsx` (add tracks panel), `app.css` (on BeastUI's tokens).
