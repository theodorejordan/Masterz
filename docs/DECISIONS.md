# Decisions

Log of technical and design decisions. Newest entries at the bottom of each section.

## Context (2026-11-10)

- Local web app that masters the owner's DJ tracks so they play at the same loudness, **without killing the dynamics**,
  and leaves already-mastered tracks alone.
- Owner's flow: Serato DJ Pro → Rekordbox → USB drive. Masterz sits before Serato's export: master in place, then
  Rekordbox imports (re-analyse in Rekordbox any track it had already analysed).
- Library (2026-11-10): ~2,700 tracks in Serato, 93% MP3 (mostly 320k, some 128k/192k and ~256k VBR), the rest
  WAV, FLAC, AIFF, M4A. Mostly house, disco, edits.
- Runs on the owner's Mac only (M1, 8 GB). Private repo (public since 2026-12-21).

## Serato (2026-11-10)

- **Tracks are picked in the app from Serato's crates** (owner, 2026-11-10), not by drag and drop: crates
  (`~/Music/_Serato_/Subcrates/*.crate`) give the exact path of every file. Drag and drop is dropped for now.
- **The crate browser shows for each track** (owner): whether it has been mastered by Masterz or is already mastered,
  and the file quality (format and bitrate, e.g. "MP3 192k" vs "MP3 320k", plus the fake-quality check).
- **The audio is replaced in place**: same path, same name, every tag copied (including Serato's GEOB frames: cues,
  loops, beatgrid, colours; and `SERATO_PLAYCOUNT`). Serato's database and crates point to files by path, so play
  count, date added and crates stay linked. Rules, to check in Serato at step 3:
  - sample-accurate: no time shift from the limiter's lookahead or the MP3 encoder's delay (cues would drift ~25 ms);
  - Serato's stale tags (auto-gain in `Serato Autotags`, waveform in `Serato Overview`) are removed so it recomputes them;
  - every original is backed up outside the library, with undo;
  - nothing is written while Serato is running (it rewrites its database and tags when it quits).
- Serato files are read with our own small parser (`src/masterz/serato.py`): the format is a flat list of
  `name (4 bytes) + length (4 bytes, big-endian) + payload` tags, strings in UTF-16 BE, paths relative to the drive root.

## Mastering rules (2026-11-10)

- **Industry reference**: club and DJ masters sit around −8 to −6 LUFS integrated, true peak ≤ −1 dBTP
  ([KAN Samples](https://kansamples.com/blogs/learn/mastering-loudness-lufs-streaming),
  [Weapon Sounds](https://www.weaponsounds.com/blogs/production-tips/mastering-techno-club-vs-streaming-lufs)).
  Stores and DJ pools don't normalise like streaming (−14).
- **The owner's 2027 crates** (200 tracks, measured 2026-11-10): median −10.5 LUFS, 10% at −8.2 or louder,
  peak-to-loudness ratio 9 to 14 dB. 165 of 200 decode with true peaks above 0 dBTP (masters at 0 dBFS, then MP3).
  Reaching −8 would need over 3 dB of limiting on about 70% of them; −9 is the compromise.
- **Target −9 LUFS** (owner, 2026-11-10; replaced by −11 on 2026-11-11, see below). Reference track: *Vince Watson – Bubbles (2023 Remaster)* (−8.7 LUFS,
  −0.2 dBTP), one of the only two loud tracks of the crates without overs.
- Verdicts (`src/masterz/classify.py`, values in `Rules`):
  - **Mastered**: loudness ≥ target − 1 LU, louder ones included. Never touched (never re-encoded).
  - **Auto**: gain + up to 3 dB of limiting.
  - **Rework**: 3 to 6 dB of limiting needed; the owner picks full target or keep dynamics per track.
  - **Keep dynamics**: over 6 dB needed; stops at 3 dB of limiting and stays quieter.
- **Processing**: gain + a transparent oversampled true-peak limiter, ceiling −1 dBTP measured on the finished MP3.
  No EQ, no multiband compression, no "enhancer": the mix stays as made. Own limiter in numpy (tested) rather than
  Matchering (needs a reference, matches EQ) or pedalboard's limiter (no true peak). Built at step 3.
- **Re-download list** (owner, 2026-11-10): tracks Masterz deems not worth working on, to find a better copy:
  - **low bitrate**: below 224k (the owner wants every 128k and 192k listed);
  - **fake quality**: the file claims 320k or WAV but its treble stops below 18.5 kHz (made from a worse file).
    Real 320k MP3s measure ~20 kHz, 128k ones ~17 kHz. Old recordings can genuinely lack treble: check by ear;
  - **clipped**: more than 5,000 decoded samples per minute above 0 dBFS (~0.1%).
    Flat-top detection was tried and dropped: MP3 encoding smears the flat tops.
  - "dense master" (peak-to-loudness under 9.5 dB) is shown but doesn't send a track to the list (see below).

## Output format (2026-11-10)

- **Same format as the source**, so the file name and extension don't change. MP3 → **MP3 320k CBR with LAME**
  (owner). Transparent in blind tests ([Hydrogenaudio](https://hydrogenaudio.org/index.php/topic,126817.0.html));
  CBR rather than V0 because some older CDJs handle VBR length and seeking badly.
- Re-encoding loses a little each time: untouched tracks are never re-encoded; a re-encode can't add quality the source lacked.

## Stack (2026-11-10)

- **Python 3.14 with [uv](https://docs.astral.sh/uv/)** (like Transcribz): numpy for the DSP, ffmpeg for decoding
  and loudness (its `ebur128` filter: BS.1770 loudness, LRA, 4x oversampled true peak), typer + rich for the CLI.
  Later: FastAPI for the local server, mutagen for tags.
- **Frontend** (step 4): Vite + Preact + TypeScript, outline / abstract / clean style like AttaqueDéfense, on localhost only.
- Measurements are cached in `reports/measurements.json` by path, size and modification time.
  Each measurement also keeps an id of its audio alone (owner, 2026-12-14): see "Serato open, Serato closed".

## Processing, as built in step 3 (2026-11-10)

- **Limiter** (`src/masterz/limiter.py`): true peak from 4x oversampling; gain starts down ~3 ms before a peak
  (lookahead + smoothing), comes back with a 100 ms release; works on the whole file, so it adds no delay.
  Gain never goes above 1: only peaks above the ceiling are turned down.
- **Loudness**: gain, limiter, measure (BS.1770 via pyloudnorm), aim again, up to 3 times, within the limiting budget.
- **Ceiling**: the limiter aims at −1.3 dBTP; MP3 encoding overshoots a little, so the finished file is measured and,
  if above −1 dBTP, redone lower by the overshoot seen.
- **MP3 timing** (measured 2026-11-10 on the 2027 crates: ~130 MP3s have a LAME/ffmpeg header with the standard
  576-sample delay, ~59 have none, 1 has 1152): with the header → decode skipping the encoder delay and re-encode with
  the header; without → drop the first 1105 decoded samples and encode without the header. Either way, players that
  read the header and players that don't see the same timing as before. Other delays: not handled.
  ffmpeg fills the header only when writing to a file, not a pipe (found by the timing check).
- **Safety checks before replacing a file**: timing identical to the original (cross-correlation, both decoding modes
  for MP3), true peak ≤ −1 dBTP, every tag frame unchanged except Serato's Autotags, backup checked byte for byte.
  Backups in `~/Masterz Backup/<same path>`, log in `~/Masterz Backup/log.jsonl`; `masterz undo` restores them.
- **Tags**: the ID3 tag is copied byte for byte (MP3) or the audio chunk alone is replaced (WAV/AIFF, same size);
  then `TXXX:MASTERZ` records what was done, and Serato's auto-gain is lowered by the loudness added.
  `RVA2:SeratoGain` (65 of the crates' MP3s, e.g. +2.1 dB) is left as is for now: to discuss.
- **Not handled yet**: FLAC (16 tracks in the library), M4A/MP4 (5), MP3 with unusual delay. (Mono WAV/AIFF: since 2026-12-22.)
- **Skipped by default**: tracks on the re-download list (`--include-flagged` to master them anyway); in the app, **Master anyway** in the track's open row (2026-12-19, see below).

## Target revised: −11 LUFS, loud tracks turned down (owner, 2026-11-11)

- Why: the real limiter on 60 tracks of the 2027 crates showed that in house/disco the kick is both the highest peak
  and most of the loudness, so limiting it lowers the loudness too. With at most 3 dB of limiting, tracks at −14 or
  quieter reach about −13.7, −14 to −12.5 reach about −12.6, −12.5 to −11 about −11.5. −9 would need ~10 dB of
  limiting (squashed). Shorter release times gain only 0.2–0.4 LU.
- Rules now (`classify.py`): **in range** (−11 ± 1) untouched; **bring up**: gain + at most 3 dB of limiting, as close
  to −11 as that allows (refused if the peaks are already too high); **turn down**: gain only, no limiter. MP3s are
  turned down with [mp3gain](https://mp3gain.sourceforge.net/) (`brew install mp3gain`): it changes each frame's
  gain field in 1.5 dB steps, no re-encoding, tags and timing untouched (checked on a real track: −3.01 dB exactly).
  WAV/AIFF: gain + dither. Turning down can be switched off (`Rules.turn_down`).
- The overall set plays about 2 dB quieter than club masters; the DJ makes it up once with the mixer gain.
- Turned-down tracks keep their own peaks: a clipped master can stay above −1 dBTP (it is on the re-download list anyway).

## Dense masters turned down less (owner, 2026-11-11)

- After the Serato test, Krisp – Sunlight (−8.7 LUFS, peak-to-loudness 9.1 dB) turned down 3 dB sounded flat to the
  owner: its master is already squashed, and quieter sounds flatter. About a third of the loud tracks of the 2027 crates
  are like it (peak-to-loudness under 9.5 dB; the loud tracks' median is 9.8).
- Rule: a **dense master** is turned down only to the top of the range (target + 1, so −10), and tagged
  "Dense master" in the app next to the file quality.

## The app, step 4 (2026-11-11)

- `uv run masterz serve`: FastAPI on 127.0.0.1:8765 only (nothing reachable from the network), serving the built
  frontend (`web/`, Vite + Preact + TypeScript, AttaqueDéfense's palette, fonts and outlined controls).
- **Crate tree** following Serato's crates and subcrates; choosing a parent crate shows every track under it.
  The opened folders are remembered in the browser; the crate is in the URL (`#crate name`), so a reload keeps it.
- **Per track**: file quality tag (e.g. "MP3 320K", "MP3 ~243K VBR"), warning tags (low bitrate, fake quality, clipped),
  "dense master" tag, loudness, a loudness line (target range, where the track is, where it goes or went), punch
  (peak-to-loudness), status (mastered with before → after, in range, bring up, turn down, re-download, not analysed).
- Opening a crate analyses its unmeasured tracks in the background. Filters: All / To do / Mastered / Re-download.
  Select, then Master; Undo on mastered tracks. Both disabled while Serato is open (shown in the top bar).
- One job at a time, progress at the bottom, failures listed with their reason.
- Settings (target, limiting budget, turn down on/off) in a panel from the top bar, saved in `reports/settings.json`.
- **How to read** panel (owner, 2026-11-11): what Masterz does, the terms (LUFS, target, peak, punch, limiting), the
  loudness line with drawn examples, statuses and tags. `?guide` in the URL opens it.
- **Sortable columns** (owner): track, file quality (bitrate; lossless highest), loudness, punch, status.
  Click: ascending, again: descending, again: the crate's order.

## Punch floor and listening (owner, 2026-11-11)

- Tracks brought up with 3 dB stopped short (Letta Mbulu – The Village −17 → −15.1): the limiting first brings peaks
  already above the ceiling down to −1, only the rest raises the loudness. Measured on 6 of them: each extra 1.5 dB
  of limiting gains about 0.8–1 LU.
- **Limiting budget 4.5 dB** by default (3 is transparent, 4–5 fine on punchy tracks, 6+ softens the kick) and a
  **punch floor of 11 dB**. Both are settings. After limiting, peaks sit at the ceiling, so punch = −1 − loudness:
  the floor caps a bring-up at −12 LUFS, the bottom of the range. A track less than 0.5 LU under what a bring-up can
  reach counts as in range.
- **Listening**: a ▾ button on each row opens its waveform and plays a 45 s excerpt, picked as the loudest 45 s after
  the first 20% of the track (skips the DJ intro); a click on the waveform moves it. Mastered tracks: Before (the
  backup) / After switch at the same moment. `/api/audio` and `/api/waveform` only serve tracks of Serato crates
  (or their backup). Not loudness-matched: Before/After play at their real levels (the difference is the point).
- Waveform zoom (owner): trackpad pinch zooms around the pointer (down to 4 s), a sideways swipe pans, "Whole track"
  resets. The waveform has 4,000 points per track for that (10,000 since 2026-11-27: about 40 per second on a 4-minute
  track, sharper when zoomed in).
- "Select to do" replaced by "Select all" (owner): selects the tracks shown (the filter applies); Master and Undo
  only act on the selected tracks they apply to.

## Left alone, job mask, speed (owner, 2026-11-11)

- **Left alone**: a track Masterz checked and deliberately didn't change (bringing it up would gain under 0.5 LU, or
  its peaks are already too high for the limiting budget) is filed under **Mastered** as "Checked, left as is" with an
  ⓘ giving the reason, not under To do. Stored in `reports/left_alone.json`, keyed by the file (size, date) and the
  settings that decided it (target, limiting, punch floor): changing one of those makes the track worth a new try.
- **Mask**: while mastering or restoring, the track list is veiled (blur) with the progress in front.
- **Speed**, 42 s → 19 s for a 6-minute track (measured), and 2 tracks at once in the app (about 1 GB each):
  LAME quality 2 instead of 0 (21 s → 7.7 s per encode, same measured error: −39.0 vs −39.1 dB); the true-peak
  envelope is computed once per track (it scales with the gain); the new file's measurement is cached directly.

## "Ready" filter (owner, 2026-11-11)

- Next to All: **Ready** = good to go: mastered by Masterz, checked and left as is, or already in range (loud tracks
  kept as they are when turning down is off included). Not the re-download list.

## Layout (owner, 2026-11-11)

- Target settings open in a side panel like the guide, one panel at a time; the wordmark goes back to the start page.

## Replace a track by a better copy (owner, 2026-11-13)

- For tracks on the re-download list (or any track): a **Replace** button at the end of the row (always shown on
  re-download tracks, on hover elsewhere) opens a drop zone under the row. The owner drops the new file; Masterz
  checks it and shows a summary (same track, how it lines up, quality, warnings, durations); nothing is written
  until "Replace and master". `src/masterz/replace.py`.
- **Same track, same timing**: the old and new audio are cross-correlated at 25%, 50% and 75% of the track (20 s
  windows). Refused if they don't match (under 50% alike: another song or another speed), if the offset differs
  along the track by more than 0.5 ms (drift: different speed or edit), or if it's over 2 s (another edit).
- **Within 1 ms in both MP3 decoding modes** (gapless-aware players and the others): the new MP3's frames are kept
  as they are, no re-encode (Serato stores cues in ms). **Otherwise** the new audio is shifted by the offset and
  encoded once (320k, the old file's gapless convention), e.g. one file with the gapless header and one without
  (~25 ms apart). The new copy may be another format (e.g. FLAC); it's written as MP3 at the old path.
- **Tags**: the old file's ID3 tag byte for byte (cues, loops, beatgrid, colours, play count, artwork, title); the
  new file's own tag is dropped. Serato's auto-gain is shifted by the loudness difference; the Masterz mark is
  removed (the new audio isn't mastered). Then the same checks as mastering: timing (both modes), tag frames.
- Then measured and mastered like any track, in the same job; not mastered if the new copy is on the
  re-download list too.
- **Backups**: the old file goes to `~/Masterz Backup/Replaced/<same path>`, before any mastering (if it had been
  mastered, its mastering backup is the one kept), never overwritten (a second replacement keeps the very first
  file). **Undo goes one step back** per click: first the new copy's mastering, then the old file comes back.
- **MP3 only**. WAV/AIFF dropped (owner, 2026-11-14); the idea, if it comes back (2026-11-13): the new copy (MP3, WAV, FLAC) decoded and written as a
  real WAV/AIFF at the old path, never an MP3 with the old extension (CDJs pick the decoder from the extension,
  and Serato links by path). In the ~710 tracks measured, 16 of the 23 WAV/AIFF are on the re-download list.
- **A slightly other speed is matched** (owner, 2026-11-19): Drifters Inc. – Rubberfunk's real 320k (CD rip) ran
  0.003% faster than the old copy (another clock: the offset grew steadily from 466 to 477 ms). The offset is
  measured at 5 points (20, 35, 50, 65, 80% of the track); if it grows along a straight line (within 0.5 ms) and the
  speed differs by under 0.1%, the new copy is resampled to the old one's speed (scipy `resample_poly`, exact
  ratio, ~1 s per track; 0.003% ≈ 0.05 cent of pitch, inaudible), then lined up and encoded once. Anything else
  still refused. In practice 20 s windows stop matching past ~0.01% on noisy material; real music holds better.
- **Full timing diagnosis, repairs proposed** (owner, 2026-11-20; `src/masterz/timing.py`): the offset is measured
  every 3 s (6 s windows) after a rough first match, and the check says which case it is, in words:
  same timing / shift (applied) · speed difference (stretch proposed) · **holes**: the offset jumps a few times by
  whole MP3 blocks (Basement Jaxx – Fly Life: the new copy lost 52, 52 and 26 ms at 3:46, 4:11, 5:51: skips you'd
  hear, cues late after them) → fill each hole from the old file (level matched, 3 ms blends), or cut the bit the
  old file skipped · a start over 2 s longer or shorter (cut, or filled from the old file). Up to 5 holes of 0.2 s.
  Repairs are proposed in the panel ("Repair and replace") and never applied without that OK. Anything else is
  refused with why (another recording, another edit, uneven drift). After writing, the timing is checked every
  few seconds again, in both MP3 decoding modes.
- **The check reads in order of importance** (owner, 2026-11-19): **Quality**, old → new (format, problems, how
  high the treble goes, the real measure) with a verdict: ✓ Better copy / = Same quality (both good, treble within
  0.5 kHz) / ✗ Not better, and why ("made from a lower-quality file"); **Replace**: same track, how it lines up;
  **Then**: what mastering will do. The button follows: "Replace and master" (black) for a better copy, "Replace
  anyway" otherwise. Add tracks shows flagged files with the same quality line.
- Dropped files wait in `~/Masterz Backup/incoming/` (deleted once applied, refused, or after a day).

## Crates per track, crate order (owner, 2026-11-13)

- Each track shows how many crates it's in ("3 crates" next to its name); hovering lists them, a click opens one.
- A switch above the crate tree: **A–Z** (Serato's names, subcrates under their parent) or **recent** (most recently
  changed first; a parent counts as recent when any subcrate is). Remembered in the browser. "Changed" is when
  Serato last wrote the crate file: it rewrites several at once sometimes (7 crates at the same minute on
  2026-11-11), so it's approximate.
- The table always fits the window (owner, 2026-11-13): the track name takes the room left and shrinks first (…);
  the Replace button sits in the status cell. Under 1200 px wide: narrower sidebar and loudness line, crate count
  without the word, Replace as an icon, "LUFS" header, "✓ −13.4 → −12.3" for mastered tracks.

## Opening a crate, analysis in the veil (owner, 2026-11-14)
- **A crate's list shows once its tracks are in and measured.** Until then the current view stays, veiled like
  during mastering: "opening…" while the list loads (shown after 0.15 s only, so a small crate doesn't flash), then
  "analysing…" with the % bar for tracks measured for the first time. No more 0 counts or a list filling in.
- **Analysis is one shared queue** (owner): a crate opened, another one opened meanwhile, "analyse all": all add
  their tracks to the same queue and move forward together (tracks picked at random, 4 at a time), never one crate
  after the other. It doesn't lock anything (read-only); while a mastering job runs, nothing new starts, then it
  carries on. Measurements reach the cache every 3 s (written aside then swapped), not only at the end. A track that
  can't be measured is tried again only when its crate is reopened. (`analysis.py`)
- Analysis never shows in the bottom bar (owner): a thin line under each crate opened (a parent counts its
  subcrates), or under every crate after "analyse all", filling up; not under the other crates that share tracks
  with the one opened, though they get measured too (owner: it looked like they were launched); the veil with the open crate's own share. The bar only comes once it's done,
  if some tracks couldn't be measured. Mastering, restoring and replacing keep their bar (their results).
- **"analyse all"**, a link next to A–Z / recent, only while some tracks of the crates are neither measured nor
  queued (1,465 of 2,219 on 2026-11-14): adds them all to the queue; while the queue runs, "analysing n%" there.
- **4 tracks measured at once** (was 3): measuring streams the audio, so memory isn't the limit; on the M1, 0.88 s
  per track with 3, 0.74 with 4, no gain with 6 or 8 (4 fast cores). The true peak (4x oversampled) is ~75% of a
  track's measuring time; the limiter's scipy version agrees within 0.1 dB but is slower, so ffmpeg's stays.
- **A click on a track opens its player** (owner); the checkbox and its cell select it for mastering.
- The veil's card sits in the middle of the list's visible part, whatever the scroll.

## Add a downloaded track to a crate (owner, 2026-11-19)
- Replaces the old flow (download → Finder → drag to `new folder 2027` → drag to Serato → rename). In a crate,
  **Add tracks** (or drop files on the list): Masterz does the rest. `src/masterz/add.py`, `web/src/Add.tsx`.
- **Add tracks opens the Mac's own file dialog** (osascript "choose file"), on `~/Music/Soulseek Downloads/complete`
  (owner, 2026-11-19): a browser's picker can't be told where to start. Files dropped on the list still work.
- **Checked first** (nothing written): quality and re-download flags, a track of the library with the same file name,
  a file already in the folder. Good files go on at once; a bad copy (low bitrate, fake quality, clipped) or a
  duplicate waits with "Add anyway" / "Skip", so the owner re-downloads right away.
- **Where**: always `~/Music/BANK/ALL/new folder 2027` (owner), renamed **"Artist - Title.mp3"** from the tags, as
  tagged (not in caps), brackets kept ("(Original Mix)"). Cleaned (owner, 2026-11-19): track numbers in front
  ("01 - ", "A1. "), junk brackets ("[Free Download]", "(320)"), the artist repeated at the start of the title
  (Bandcamp: "Sub Basics" / "Sub Basics - Corners" → "Corners", in the title tag too); "/" and ":" replaced.
- **The download goes to the Trash** once added (or once a replacement is done): the file of the same name and
  same bytes, in `~/Downloads` or in SoulseekQt's `~/Music/Soulseek Downloads/complete/<user>/<folder>/`; from
  Soulseek, its folders up to the user's one too, as long as nothing else is in them (another track from the same
  user stays, with its folders). No copy of the download is kept any more (`~/Masterz Backup/Added/` dropped). The browser can't move
  the file in Downloads: it's copied; the download as it came is also kept in `~/Masterz Backup/Added/`.
- **Formats** (owner, 2026-11-19): a switch next to Add tracks, **MP3 320 / AIFF / WAV**, remembered in the browser,
  says what a lossless download (WAV, AIFF, FLAC, ALAC) becomes; a lossy one (MP3, AAC…) always ends as MP3 (an
  AIFF from an MP3 would only be bigger). Tags and cover art carried over (ffmpeg). Replace keeps the old file's
  format: Serato links the track by its path, extension included.
- **One encode** (owner): a non-MP3 download is mastered first (same rules as `master.py`: gain, limiter, ceiling
  checked on the MP3) and encoded once, 44.1 or 48 kHz. Nothing to undo then (no unmastered MP3 ever existed):
  re-add the file if needed. WAV/AIFF results are mastered in place like any track (backup, Undo).
- **Caps** (owner): title and artist in capitals (from the file name "Artist - Title" when the tag has none);
  album and file name left as they are; every other tag frame kept byte for byte.
- **Mastered** like any track (same rules, backup, undo); not if it's on the re-download list. Serato can stay open:
  it doesn't know the new file yet, so it won't rewrite its tag.
- **Into the crate**: one entry appended at the end of the `.crate` file, after a backup
  (`~/Masterz Backup/Crates/`), written aside, read back, then swapped. Only with Serato closed (it rewrites crates
  when it quits): otherwise the track shows "when Serato closes" and goes in as soon as it's closed (checked every
  5 s, `reports/pending_crates.json`). This lifts "never touch the crates" for appending only (owner, 2026-11-19).
  Serato's database is never written. **Serato test passed (2026-11-19)**: Sub Basics – Corners showed in its crate,
  title and artist in caps, added that day; Serato analyses it (BPM, key) with Analyze Files, which no other
  program can start.
- **Crates kept in sync** (owner, 2026-11-19): `/api/state` (asked every 3 s) carries a version made of the crate
  files' dates; when Serato (or Masterz) changes a crate, the app reloads the crate tree and the open list.

## Redesign on BeastUI (owner, 2026-11-27)

- The whole app moves to [BeastUI](https://theodorejordan.github.io/BeastUI/) 0.1.x (`@beastui/css`,
  `@beastui/preact`) with its **`tool` theme** (square corners, 28 px controls, 32 px rows, mono numbers, one amber
  signal, lowercase chrome). Masterz-only values (colours, radius, motion) go in a small theme file of token values,
  never in a copied component.
- **Order: redesign first, then migrate** (owner): HTML mockups of the new layout and screens, with BeastUI's real CSS
  and fake data, then the move straight to the new design, one screen and one commit at a time.
- **The layout plans for coming features** (not built now):
  - a **home page**: a library dashboard (data viz: loudness spread, file quality, progress by crate) and priorities
    (e.g. the most played tracks that are low quality or not mastered yet, from Serato's play count);
  - **Rekordbox as a second library** next to Serato, for Rekordbox users: its playlists, mastering its tracks,
    its cues kept (they live in Rekordbox's database, not in the file). Writing for Rekordbox must be checked
    before it's built.
- **Side panel** (owner): one panel opened from the top right, with **settings, how to read and about** (the app's
  purpose, how it works, built with BeastUI). It doesn't block the page; any other action closes it, except an
  action that opens the panel, which swaps its content. That's a system change: BeastUI issue
  [#6](https://github.com/theodorejordan/BeastUI/issues/6); built here until it ships.
- **Stay in Masterz** (app pieces): the Replace/Add drop zone, the waveform and player, LoudnessLine.

### Mockups, round 1 (owner, 2026-11-27)

The mockups: [Masterz Redesign](https://claude.ai/artifact/QJjPrvdYHRUNdQk3goyHDJ) (private page, v10: fake data, BeastUI
0.1.0's real CSS, `tool` theme, light and dark). Read it with the Artifact tool (`action: "read"`) before migrating.
Decided on it:

- **Top bar**: BeastUI docs' bar (`apps/docs/src/styles/docs.css`, `.docs-bar`): a control with 12 px above and
  below plus its line (53 px in `tool`), wordmark in Outfit 300 24/32 (the letter spacing goes). Right side: the
  Serato state and the panel button only. No "library" item in the left menu: the wordmark opens the home page.
- **Home = library page**: 4 key figures (analysed, ready, to do, re-download), loudness spread with the target
  range in amber (the `tool` theme's only signal), file quality, **first in line** (the most played tracks that
  need work, from Serato's play count, with their action), progress by crate (ready / to do / re-download).
- **Crate**: one 24 px edge for the title, filters, checkboxes and names. **Add tracks** sits in the crate's toolbar
  next to Undo and Master (tracks go into the open crate). Rows are 32 px, like the tree's; controls 28; buttons in
  a row 20. Status glyphs change shape (empty circle to do, half to turn down, filled tick ready, red diamond
  re-download). After the label, one number: the change in dB, done or planned ("bring up +1.2", "turn down −3.2",
  "mastered +1.1"); where it lands is in the loudness column and on the line. Short labels ("left as is", "not
  analysed") and a narrower loudness line (88 px for −20 … −4 LUFS) give the room to the track name.
- **Other crates**: a tag after the name **only when the track is in other crates**: the count of *other* crates,
  then an open cardboard box (drawn here, close to Serato's crate idea, not its icon). Hover (or click, keyboard)
  lists them ("also in"); a click opens that crate.
- **Player**: as today (pinch to zoom, swipe to pan, "whole track" once zoomed), 10,000 points, no options.
- **Mastering**: the veil covers the whole crate (title, filters, buttons, table); the tree and panel stay usable.
- **Replace**: "replace and master" and "cancel" are secondary buttons; the only filled button on screen is Master.
- **Side panel**: one panel from the top right, **full height over the top bar**, its head as high as the bar.
  Tabs: settings (mastering values, then **appearance: system / light / dark**), how to read, about (purpose, the
  three steps, "built with BeastUI" with its link, versions: masterz 0.2.0 planned).
- **Rekordbox hidden until it's built**: no library choice anywhere for now. When it comes: a first-launch screen
  to pick Serato or Rekordbox, and the same choice at the top of the settings (two big cards, a confirmation
  saying what reloads; nothing is written).
- **Case**: `tool` renders chrome lowercase; file formats keep their capitals with `.b-keep` ("MP3 320").
- **BeastUI issues opened** (built here until they ship, each local workaround commented). **Shipped in 0.1.5 (2026-12-07) and swapped in: #7, #8, #9, #10** (the popover list of #10/#12 stays local until #12):
  [#6](https://github.com/theodorejordan/BeastUI/issues/6) non-modal drawer,
  [#7](https://github.com/theodorejordan/BeastUI/issues/7) buttons in a detail row shrink,
  [#8](https://github.com/theodorejordan/BeastUI/issues/8) link button,
  [#9](https://github.com/theodorejordan/BeastUI/issues/9) small segmented control,
  [#10](https://github.com/theodorejordan/BeastUI/issues/10) clickable tag,
  [#11](https://github.com/theodorejordan/BeastUI/issues/11) `--b-size-bar`,
  [#12](https://github.com/theodorejordan/BeastUI/issues/12) hover card.
- **BeastUI 0.1.6 (2026-12-10)**: bumped. The table's open button now draws its own chevron, so Masterz's
  (`.mz-chevron`, Tracks.tsx) is removed: there were two per row. Also in 0.1.6, **not swapped in yet** (to do once
  the screen work in progress is committed): `unavailable` on `Button` (replaces `Unavailable.tsx`),
  `--b-notifications-inset-block-end` (replaces `--mz-jobbar-h` in App.tsx), `--b-size-bar` (#11), the quiet tag,
  tooltip text wrapping in a table cell.
- **Migration step 1 (owner, 2026-12-02)**: BeastUI **0.1.3**, exact versions (updates on purpose, screenshots
  comparable). **No Masterz theme file**: plain `tool` and its colours; the file comes with the first Masterz-only
  value. **Light mode locked** (`data-mode="light"` on `<html>`) while `styles.css` is light only: without it, a Mac in
  dark mode turns the browser's own controls dark on a light page.
- **Migration step 2, the shell (owner, 2026-12-02)**:
  - The **thin analysis line under a crate stays**. BeastUI's `<Tree>` has no room for it, so the tree uses the
    `b-tree` CSS classes in our own `CrateTree.tsx` (a row slot in `<Tree>` could become a BeastUI issue).
  - Settings kept a Save button here; **dropped 2026-12-07** (owner): see Screen review before v0.2.0.
  - Appearance (system / light / dark) is remembered in the browser (`masterz.appearance`) and applied in
    `index.html` before the first paint. `styles.css`'s colours point at BeastUI's tokens until it's removed.
  - Serato open: the dot takes the signal colour (amber), no longer red. "What Masterz does" moved from how to read
    to about.
  - The about tab reads the versions at build time (`pyproject.toml`, `@beastui/css`).
  - **Crates stay usable during a job** (owner): only the crate the job started from is veiled; the others can be
    browsed (their buttons wait for the job, and the server pauses analysis meanwhile). The job's crate shows its
    progress as the thin line in the tree. The job's crate is kept in `sessionStorage` for a reload.
  - Panel tabs: **mastering, appearance, how to read, about**. Appearance is its own tab, for later options (text
    size…). The panel is 460 px, each value has a full explanation, Save sits on the right. More room between a
    field and its hint than BeastUI's 4 px: local for now, maybe a BeastUI issue.
  - A–Z ⇄ recent scrolls the tree to the open crate.
- **Migration step 3, the crate (2026-12-02)**: as the mockup, plus what the app already did:
  - **Replace stays on every MP3**: filled red on a track to re-download, quiet and shown on the row's hover on the
    others (any MP3 can get a better copy).
  - No listen chevron: the track's name (or the row) opens the player, as in the mockup.
  - No "select all" link (owner): the checkbox at the top of the table selects and clears.
  - No counts line under the title (owner): the filters already show them.
  - Tags to look at are yellow (`b-tag` warn), no longer red outlined; the guide says so.
  - **Other crates in their own column** (owner), as before the redesign, not after the name: the tag (count of
    the other crates + box), sortable by that count; its list opens and closes at once on hover, no "also in" heading.
- **Migration steps 4–6 and 8 (2026-12-03)**: the **home page (step 7) moves out of `v0.2.0`** (owner): it needs new
  API data, so `v0.2.0` ships with the current start page and the home comes as `v0.3.0`. The veil is BeastUI's
  `<Veil>`; Replace's zone and check stay one after the other (zone, then summary); the Add banner stays at the top
  of the crate. `styles.css` removed: the app's CSS is `app.css` on BeastUI's tokens.
- **Still open** (decide during the migration): job steps (analyse → master → check → write) or one line; Replace's
  drop zone and check summary side by side or one after the other; the Add banner at the top or a line at the
  bottom; a second histogram "after mastering" on the home page; Space to play in the player.

## Welcome screen, start page with states, folders as settings (owner, 2026-12-03)

- **The welcome screen comes first** (owner): until a Serato library is connected, the page shows what Masterz is for (one
  line, the three steps, "read-only") and one thing to do. "No Serato library found" is the *result* of a search, not
  the starting point: it only shows after the user pressed **Find my Serato library**. No sidebar and no "Serato closed"
  dot before a library is connected (they mean nothing yet); only the settings button stays.
- **Finding the library** (`serato.scan`, `folders.py`): looks in the usual places, not a walk of the disk. Serato keeps
  `_Serato_` in the Music folder of the main drive and at the root of every external drive it imported from
  ([What is in the _Serato_ folder?](https://support.serato.com/hc/en-us/articles/204022904-What-is-in-the-Serato-folder),
  [Backing up and moving your library](https://support.serato.com/hc/en-us/articles/202305054-Backing-up-and-moving-your-library-to-a-new-computer)):
  `~/Music/_Serato_` and `/Volumes/*/_Serato_`. Read-only. Each one found shows its crates and tracks; **"Use this
  library"** connects it. An empty one (no crate) shows greyed, "empty library", and can't be connected.
- **The scan's answer is shown, not flashed** (owner, 2026-12-03): the places it looked in appear one line after the other
  (looking… → found / found, empty / nothing there), then the answer fades in (cards, or "No Serato library found").
  The scan is instant: the wait is **deliberate presentation** (about 250 ms a place, 0.7 s at least, 1.2 s at most; the
  button stays pending), accepted by the owner. None of it with `prefers-reduced-motion`. The list is the real list of
  places checked (`looked` from the API), matched client-side with the libraries found. `LibraryFinder.tsx`.
- **Or point at the folder** (owner): "Choose the folder…" opens the Mac's folder dialog (osascript, as Add tracks does:
  a browser can't give a real path); the `_Serato_` folder itself or the folder holding it (Music, a drive) both work.
- **One library at a time.** Several found (internal + external): the user picks one. Merging crates of several
  `_Serato_` folders (paths relative to each drive, names that repeat) is parked.
- **The owner sees the welcome once** too: nothing is connected silently, even when `~/Music/_Serato_` exists.
- **Settings > Folders** (owner: all the ways to find the folder, and the other folders): Serato library (scan, choose,
  change, disconnect: back to the welcome screen, nothing deleted), **add folder** (no default any more: it was the owner's
  `new folder 2027` in code; must be on the library's drive, since crates store paths from the drive root), **downloads**
  and **Soulseek downloads** (defaults `~/Downloads`, SoulseekQt's usual folder; Reset), **backups** (shown, **not
  settable**: moving it would cut Undo off from the backups already in it). Stored in `reports/folders.json` (git-ignored),
  `src/masterz/folders.py`; API `/api/folders` (get, put), `/scan`, `/pick`. Nothing can change while a job runs.
  Tracks waiting for a crate (`pending_crates.json`) wait while no library is connected.
- **CLI**: `masterz connect [folder]` does the same (scans when no folder is given; refuses several or none). The other
  commands say so when no library is connected.
- **Start page states**, computed once (`libraryState`, `api.ts`) and read by the page and the sidebar, so they never
  disagree: **unconnected** (the welcome screen) · **empty** (connected, no crate: "Make a crate in Serato", sidebar
  "No crates yet") · **fresh** (nothing measured: **Analyse all** is the one primary button) · **partial** (counts,
  progress while measuring) · **ready** (where the dashboard, step 7 / `v0.3.0`, will grow). `/api/state` carries
  `serato_dir`; `/api/analysis` carries `library` and `measured`.
- Every state of the welcome and the start page shows **"Try the demo · soon"**, disabled: its place is known; step 10
  (Fly.io) turns it on.
- Also on the start page: the three steps and the 3 crates changed most recently in Serato (a parent counts its subcrates'
  tracks, like the sidebar). The sidebar's title carries the crate count; its A–Z / Recent switch hides with fewer than
  2 crates.
- BeastUI: built on the `b-empty` CSS classes (no Preact component yet); an `<Empty>` component is a possible BeastUI
  issue (not opened). Theme stays plain `tool`.

## Screen review before v0.2.0 (owner, 2026-12-07)

The owner's review of the screens, split in three lots (owner): **lot 1** in `v0.2.0` (screen fixes), **lot 2** before the
demo goes online, **lot 3** later (`v0.4.0`+, with the home dashboard).

- **Lot 1, built (2026-12-07)**:
  - **No veil while mastering, restoring or replacing** (reverses round 1's "the veil covers the whole crate"): a veil
    over 20 tracks to master 2 made no sense. A row being worked on shows **one bar across loudness, punch and
    status** with its step and percent ("mastering · checking timing 75%"); the others of the job say "Waiting"; the
    rest of the list stays usable (sort, filter, listen). The job's tracks can't open their player (their file is
    about to be replaced). The job's progress shows in the bar at the bottom. **Real progress per track** (owner):
    `master.py` reports its steps (decoding, limiting 1/3…, encoding, measuring, turning down, checking timing,
    writing), each with the share of the work it ends at (rough, from a 6-minute MP3), never going back; the pool's
    workers write them into a `multiprocessing.Manager` dict the server reads (`/api/job` → `progress`). Restoring has
    no steps: its bar sways. `/api/job` also gives `paths` and `active`; in the mastering pool, the first
    `MASTER_WORKERS` running futures (the pool marks one more running than it works on). **Adding keeps the veil**: its
    rows aren't there yet. Checked in the demo with Playwright (2026-12-07).
  - **Failures as notifications**, bottom right, with the reason (BeastUI's `<Notifications>`), until closed; more than 3:
    one for all, the reasons under "Why" in the job bar. A file that can't be read says so in words, under the track's
    name (2026-12-22), never ffprobe's command. They sit above the job bar (its height, read live), not over
    its buttons.
  - **A chevron before each track's name** (reverses step 3's "no listen chevron"): open or closed at a glance.
  - **Status and File columns at a fixed width** (11rem, 13rem), so columns don't move with a filter or a job. File:
    option B of three (owner): fixed width, the quality and one flag, the rest behind "+n" (A, moving it to the end,
    left the quality far from the name; C, quality as text and the flag in the status, was a bigger change).
    **Since 2026-12-22** (#22): a flag that would be cut goes behind "+n" too, measured in the browser, and "+n" opens a
    popover (hover, keyboard focus) with each tag and what it means. The column's width doesn't change.
  - **Undo on the row**, on hover, next to Replace (the toolbar's Undo still does a selection); **Master this track**
    and Undo also in the open row (owner).
  - **Other crates' tag quieter** (subtle border, muted ink): local override of BeastUI's clickable tag, commented, until
    a quiet clickable tag exists in BeastUI (issue to propose).
  - **Open row, option A** (owner): it fills the row edge to edge on the raised surface (as before BeastUI, the old
    `--felt`), the excerpt on the page's ground behind the waveform (the old `--ground`); controls, waveform with its
    start and end times, then under a hairline the figures the row doesn't show (loudness before → after, true peak
    with its sign, punch, real treble).
  - **Soulseek is an option, off by default** (most Serato users don't use it): Settings > Folders has a switch; on, it
    takes SoulseekQt's usual folder if it exists, else asks. Off: Add tracks opens on Downloads, and Soulseek's folders
    aren't looked in nor cleared. **The owner turns it on once** (it was implicit before).
  - **mp3gain missing**: turning an MP3 down says "mp3gain isn't installed… brew install mp3gain" instead of
    `[Errno 2]`, and `masterz serve` warns at start when ffmpeg or mp3gain is missing. It's a required install (README);
    the Fly.io image installs both (`Dockerfile`), so demo visitors install nothing. The owner's Mac lacked it
    (2026-12-07): every turn-down failed, so no demo track got mastered and no Undo showed.
  - **Settings save themselves** (owner, no Save button): a switch at once, a number 0.6 s after typing stops; a value
    outside its range isn't saved, the field says so ("a value from −16 to −6. Not saved yet."); "Saved" shows after.
    The list reloads with the new verdicts: tracks to do follow the new target on their own (checked: target −11 → −9
    moves 5 tracks from to do to ready, back to −11 puts them back).
  - **Each track updates as it finishes** (owner): the list reloads on each result of the job, so a track goes from to
    do to mastered by itself, not when the whole job ends. Rows of a running job (the one with the bar and those waiting)
    are greyed, with no checkbox and no player; a track mastered from its open row closes it and can't be reopened
    until it ends.
  - **The open row opens like the segmented control's thumb moves** (`--b-duration-3`, `--b-easing-move`; none with
    reduced motion); opening another row closes the one before at once. A row's Undo on hover is hidden while it is open
    (the player has its own). The crate tree's A–Z / recent is the normal segmented control size, as before/after
    (owner): no constraint in the sidebar (28 px control in a 248 px column), so BeastUI #9's small size isn't used there.
    "WAV/AIFF 16-bit" reads "WAV 16-bit" or "AIFF 16-bit". File column 11rem (176 px) with no padding at its start: the
    widest content in the demo is 164 px ("MP3 320k" + "dense master"), so the owner's 160 px would cut it; shorter flag
    labels ("dense", "fake") would allow it. **Closing is animated** like opening (it was an instant removal before; a
    12 px sliver of padding also stayed open, now inside a child): a row closed to open another folds away as the other
    opens (`leaving` in `Tracks`). **The waveform's place is a skeleton** (BeastUI's `b-skeleton`) at its exact size
    (1072 × 64 px, same row height before and after), so nothing pops in.
  - **Quality is the user's to define** (owner, 2026-12-07; built the same day), so a library of WAV files isn't judged as
    an MP3 one. Settings > **Quality**, saved at each change: **Quality you aim for** (`target_format`: MP3 320k, AIFF
    or WAV; what Add makes of a lossless download, replaces the format switch that had no control left in the UI; a
    compressed download always stays an MP3) and **Flag files below** (`min_bitrate_kbps`: Lossless only, 320 … 128
    kbps; below it a compressed file is flagged "low quality" and skipped by mastering; "Lossless only" = 10000, so every
    MP3 is flagged). Defaults keep the old behaviour (MP3 320k, 224). Fake quality (missing treble) and clipped stay
    automatic. The flag's tooltip names the user's own minimum. Not done: Replace is still MP3 only, so in a WAV library
    a flagged MP3 can't be replaced in the app; extending Replace to WAV/AIFF would revisit the 2026-11-14 decision.
  - **Texts are generic, with the recommended value** (owner): each mastering and quality hint ends with "Recommended: …"
    (values from the server's `defaults`, `Rules()`), and the guide's loudness-line examples follow the target in the
    settings (in range, to do, mastered are placed from the target and tolerance).
  - BeastUI issues opened (2026-12-07, with the owner's go): [#20](https://github.com/theodorejordan/BeastUI/issues/20)
    tooltip text out of its box in a table cell, [#21](https://github.com/theodorejordan/BeastUI/issues/21) detail row
    chevron and motion, [#22](https://github.com/theodorejordan/BeastUI/issues/22) quiet clickable tag,
    [#23](https://github.com/theodorejordan/BeastUI/issues/23) disabled button that says why,
    [#24](https://github.com/theodorejordan/BeastUI/issues/24) notifications above a bottom bar.
- **Settings changed: mastered tracks are re-flagged** (owner, 2026-12-07, option B; built the same day). "To do" alone
  wasn't enough: Master refuses a mastered file, and a second pass would degrade it (MP3 re-encoded, limiting stacked
  past the budget). So the **tag keeps the recipe** (`aim`, and `budget` for a bring-up; `dense` for a turn-down, see
  `classify.recipe`), and `classify.is_stale(info, rules)` asks the *original's* loudness (`lufs_before`, already in
  the tag) what the current settings would do: **another verdict** (now in range, the other way, turn-down switched
  off) = stale; **same verdict, other aim or budget** = stale only if the track now sits outside the range, so a target
  moved a little around a track already in range sends nothing back (a raw fingerprint of the settings would have
  flagged hundreds of tracks for no gain); **an old tag without a recipe** = stale only if outside the range (a
  bring-up that stopped short because of its limiting budget can be flagged once; the redo then ends "left as is" and
  the track settles). The row reads **"Settings changed"** (column width: "Mastered · settings changed" doesn't fit
  11rem; the tooltip says it), counts in **To do** and its filter, not in Mastered or Ready. **Master on it = redo**
  (`master.redo_one`): `undo` from the backup, then judged and mastered like a new track, in the same job as the
  others (the job stays `master`, the row says "restoring the original"). If the original suits the new settings, it
  is just put back; if mastering fails or is left alone after the restore, the original stays (a safe state, never a
  half-done file). No backup = no redo: the status says why, Master stays off. The backup is never a mastered file
  (`master_track` still refuses a tagged one). Undo works on a stale track as on any mastered one.
- **One Settings tab** (owner, option B): Settings (appearance first, then mastering, then quality, one section each,
  one "Saved" line), Folders, How to read, About: 4 tabs instead of 6. Hints are one sentence plus "Recommended: …"; the
  long explanations live in How to read, which already had them. The format choice shows, under it, what it does to a
  download: WAV, AIFF, FLAC, ALAC → the chosen format; MP3 stays MP3; AAC → MP3 320k (re-encoded: one more lossy
  pass); a compressed file never becomes lossless; with "Lossless only" and a lossless target, an MP3 you add is
  flagged. BeastUI: app changes (a settings section, a field with its recommended value could become system if
  AttaqueDéfense wants them: not proposed).
- **Lot 2, built (2026-12-07, not committed)**, with the owner's choices: **a modal at a visitor's first visit** to the demo
  (`localStorage`, then from the "Demo · your own copy" tag, which became a button); **Add, Replace and the Folders tab
  stay visible in the demo, greyed, with the reason** (a local `UnavailableButton`: `aria-disabled` and a tooltip,
  because BeastUI's `<Button>` overwrites `aria-disabled` and a native `disabled` button fires no hover; BeastUI #23);
  Replace on a WAV/AIFF reads "MP3 only for now"; Add and Replace by dropping a file in the demo **left out** (owner: a
  later lot, it needs upload limits and ffmpeg on strangers' files); **"What's new" modal after an update** (option 2,
  owner), one per version in `Tour.tsx` with a plain explanation and a picture each (`web/src/whatsnew/*.webp`), shown
  once per version once a library is connected, never in the demo; **a Changelog tab** in the panel renders
  `CHANGELOG.md` itself (denser), with a button to show "What's new" again; the "Download on GitHub" link is a constant
  (`GITHUB_URL`, empty) shown only when the repo is public. **Not done**: the version bump to 0.2.0 (at release: the
  What's new modal only shows when the running version has an entry).
- **Lot 2, original plan**: a modal on arriving at the demo (your own copy, reset after an hour, what's app-only); features
  not in the demo shown **disabled with why** rather than hidden (`aria-disabled`, so the reason can show); Add and
  Replace in the demo by dropping a file (it's phase 2, "drop a track", by another name; the folders stay off); a
  "Download on GitHub" link; the `v0.2.0` changelog entry, and what's new shown after an update (modal or notification:
  to decide). The app is to be downloaded from GitHub, the site is the demo only: needs step 9 (the repo isn't public yet).
- **Lot 3, planned, to discuss before building**:
  - **Crate title and subtitle editable in place** (owner): a subtitle is Masterz's own (Serato has none), stored by
    Masterz; a placeholder when empty, a pen to edit, no field look: the text is typed in place on its own ground.
    **Subtitle built 2026-12-22** (#7), details left to the agent by the owner: no pen (the placeholder is enough), one
    line of 200 characters at most, saved 0.6 s after the last key and on leaving, in `reports/subtitles.json`, also while
    Serato is open. Keyed by the crate's full name: a crate renamed in Serato loses its subtitle on screen; the text
    stays in the file. Crate notes (#8) are set aside (owner, 2026-12-22).
  - **Right click on a crate in the sidebar opens a small popover menu at the pointer** (owner: one list of actions,
    no submenu, like a "Hide from sidebar" menu), e.g. "New subcrate". A "+" button makes a crate.
  - **Creating crates** breaks "never change the crates": a new `.crate` file only, Serato closed, backup, after a test
    in Serato (`neworder.pref` to read first). **Renaming** later: the crate's file, every subcrate's, and
    `neworder.pref` must change together.
  - Notes per crate (stored by Masterz; a note under the title rather than a floating window, to discuss), search in
    the sidebar (crates, subtitles, tracks), resizable sidebar.
- **Future feature: Replace for WAV and AIFF** (owner, 2026-12-07): the 2026-11-14 decision (MP3 only) can change, but not
  now. Why it comes up: with Settings > Quality aiming at WAV or AIFF, a flagged MP3 can't be replaced in the app. Until
  then, lot 2 shows Replace **disabled with its reason** ("Replace works on MP3 only"), not hidden. To build later: the
  timing check and repairs on PCM, replacing the audio chunk while keeping tags, then a Serato test (cues, plays, crates).
- **BeastUI issues still to propose**: resizable splitter (sidebar); context menu; maybe a floating window (notes).

## Showcase: public demo and public repo (owner, 2026-12-02)

- **Goal**: show Masterz on a resume, not run a service. Visitors (recruiters, mostly) don't have Serato, so the site
  must work with nothing to grant or install. DJs who like it download it from GitHub and run it locally.
- **Hosted demo** (step 10), two modes, any browser:
  1. **Demo library**: fake crates with about 10 tracks under a licence that allows sharing them (CC0 / CC-BY, e.g.
     Free Music Archive, or the owner's productions), never tracks from the owner's library. Analyse, master,
     listen before/after.
  2. **Drop a track**: any MP3/WAV in, analysis + mastered version + before/after, download; limits on size and
     length (about 15 min), files deleted right after.
- **Same code, demo mode**: the server runs Masterz with a setting that points it at the demo library, not a separate
  version. Each visitor gets their own copy of the demo crate (temporary folder, deleted after about an hour), so
  visitors never change each other's files. One track processed at a time on the server, the rest queued.
- **Hosting: Fly.io**, `shared-cpu-1x` with 1–2 GB, stopped when idle and started on the next visit (a few seconds'
  wait then). For about 10 users a day: around an hour of running a day, a few dollars a month
  ([pricing](https://fly.io/docs/about/pricing/), to check). Memory: the limiter is already float32 and chunked; a
  track's real peak (estimated 400–700 MB for 6 min) is measured before choosing the machine size.
- **Not done**, and why:
  - working on a visitor's own Serato library from the hosted site (browser folder access, File System Access API):
    Chrome/Edge only, every track uploaded and sent back, no check that Serato is closed; few visitors have Serato;
  - mastering in the browser (WebAssembly): a big rewrite, slow on long tracks;
  - accounts and login: nothing needs them.
- **Public repo** (step 9): before it goes public, the owner's paths become settings with a first-launch setup
  (add folder, Downloads/Soulseek, Serato folder, backup folder), a README (why, screenshots, how dynamics and
  Serato data are kept, link to the demo), a licence (MIT unless the owner prefers otherwise), and a check of the git
  history for anything personal (if needed, a clean copy without history, decided with the owner). Installing stays
  a developer job (brew, uv, npm) for now; a release with the app prebuilt can come later.
- **Done (2026-12-10)**: licence **MIT** (owner). History checked: no audio, no secrets, no local paths; commits
  keep the personal author email (owner: fine for now, no history rewrite). Crate names removed from README and
  CLAUDE.md examples. **Install script** `install.sh` (owner chose it over a prebuilt release or a .app): one line
  `curl … | bash`, checks Homebrew, installs uv/ffmpeg/mp3gain/node/git, clones to `~/Masterz` (`MASTERZ_DIR`),
  builds the web app, adds a `masterz` launcher in `~/.local/bin` (no argument = `serve`); run again to update
  (`git pull --ff-only`). Never touches music or Serato. A prebuilt web app in a GitHub Release (no node) can come later.
  **Confirmed (owner, 2026-12-17)**: `install.sh` over `uvx` from GitHub, which would only save node and the clone, since
  ffmpeg and mp3gain need brew anyway.
- **README media (owner, 2026-12-17)**: an animated tour, not a real video. `docs/media/record.py` plays a scenario in the
  demo (free-licence tracks, never the owner's library) in a headless browser, zooms on each feature and writes
  `docs/media/tour.webp` (960×540, 12 fps, about 2.8 MB, kept small because it stays in the git history) and
  `docs/media/screenshot.png`. Run: `uv run --with playwright --with pillow --with numpy python docs/media/record.py`
  (needs `python -m playwright install chromium` once, ffmpeg and a built `web/dist`).
- **History rewritten (owner, 2026-12-18)**, replacing "fine for now, no history rewrite" above: a public repo would
  expose the personal email to scrapers (spam, targeted phishing). All commits, the three tags and `pyproject.toml`
  (`authors`, present in every version) now use GitHub's noreply address; the repo's git identity is set to it
  (`git config --local`). Done with `git filter-repo` (mailmap + replace-text), checked (no trace left, only that
  line differs), then `push --force` of `main` and the tags `v0.1.0` to `v0.3.0` (all commit ids changed; the releases
  stay). The old state is kept in a mirror backup outside the repo (`Masterz-backup-before-rewrite.git`): delete it
  later, never publish it. Old commits stay reachable by id on GitHub until it purges them: ask GitHub support before
  going public if that matters.
- **Order**: the BeastUI redesign (step 8) first, so the demo shows the new look.
- **Order changed (owner, 2026-12-04)**: the demo is built now, alongside the end of step 8; the screens are checked
  by eye and `v0.2.0` released **before** the site goes public. The repo doesn't need to be public for the demo.

### Demo, phase 1: the demo library (built 2026-12-04)

- **One folder per visitor** (option A, owner 2026-12-04), rather than one shared library reset every hour (a visitor
  could land on someone else's mastered crate) or one machine per visitor (slow, costly). A cookie names the session;
  the request runs "inside" it through a context variable (`workdir.py`,
  [contextvars](https://docs.python.org/3/library/contextvars.html)): settings, measurements, folder settings and
  backups resolve to `<session>/reports` and `<session>/backup`. It follows into job threads (`copy_context`) and
  worker processes (`workdir.call_in`). The app itself is unchanged when no session is set.
- **A session's folder**: the demo tracks as symlinks to read-only originals (instant, no disk used; mastering
  writes a new file and swaps it in, so the originals never change), crates written for that folder, the
  measurements made at build time (crates open at once). Left alone an hour → deleted; at most 40 (the one idle the
  longest goes). A visitor back later gets a fresh copy under the same id, so an open page keeps working.
- **One job per visitor, one track at a time on the machine** (the others wait their turn, shown in the job bar).
- **Not in the demo**: folders (scan, pick, change), Add, Replace: they need the visitor's disk or a file of theirs
  (Drop a track is phase 2). Blocked on the server (403), hidden in the app. No Serato state in the top bar: a "Demo ·
  your own copy" tag instead.
- **Tracks** (owner, 2026-12-04): 23 house and techno tracks (2004–2021, 15 netlabels, Internet Archive), **CC0, CC BY or CC BY-SA only** (never NC, ND,
  nor a Bandcamp "free download" without a licence: free to download is not free to share). Mostly from Internet
  Archive's netlabels, licence checked in each item's own metadata. Variety made at build time, from those sources:
  WAV, AIFF, a fake 320 (encoded at 128 then 320), a real 128; changing format is allowed even under ND
  ([CC FAQ](https://creativecommons.org/faq/)). Each one credited with its licence in About (CC BY asks for it); a
  BY-SA track's mastered version stays under BY-SA. Two choices of the build: one 20 kbps file kept (a track to
  re-download), the second one dropped; the Public Domain Mark on Sean Devine's two tracks is the artist's own
  (weaker on paper than CC0: his CC0 release SICMON021 can replace them). Verdicts: 6 bring up, 7 in range, 10 turn
  down, a fake 320 flagged.
- **Tracks revised (owner, 2026-12-07)**: 16 of the 23 were on the re-download list (2005 netlabel MP3s at 160–192k),
  so mastering hardly showed. Now **24 tracks: 9 bring up, 8 turn down (2 dense masters), 4 in range, 3 to
  re-download**, one per flag (daniel tischer 128k: low bitrate; Ol: fake 320; Derek Scott: clipped). Kept: those
  three, Wolfgang Raspe, Codes And Notes. 19 new ones, real 320k MP3s or lossless (2011–2023, Monofonicos,
  echolutionsounds, Tranzmitter, Yarn Audio, Noisybeat, Unfound Sound, inoQuo, monoKraK, Sick Monkey), licence read in
  each Internet Archive item's own metadata (CC0, CC BY, CC BY-SA). Left out: Chris Korda – Gridlock (BY-SA from the
  artist, but first released on a label that may hold the master). Shango – Chimborazo Dub is built as MP3: the build
  resamples WAV/AIFF to 44.1 kHz, and this 48 kHz / 24-bit FLAC then measured a 17.1 kHz cutoff (fake quality).
  Mastered in the demo with Playwright: 16 mastered, Callejas – Páramo 1 left as is (would gain +0.2 LU). Bring-ups
  stop at −12 to −15 (limiting budget and punch floor: dynamics kept), Pheek – No Tango −19.3 → −13.4.
- **The audio is not in git**: `demo/tracks.json` (sources, licences, what each becomes, its crates) is; the files
  (`demo/source/`, built into `demo/library/` by `masterz demo build`) are git-ignored and sent with `fly deploy`,
  which builds from the local folder. ~250 MB of audio would weigh on every clone.
- **Hosting**: `Dockerfile` (Node builds the app, then Python + ffmpeg + mp3gain), `fly.toml`: one `shared-cpu-1x`
  machine with 2 GB and 2 GB of swap (sessions live on it: first deploy with `--ha=false`), stopped when idle like
  AttaqueDéfense, no volume (nothing to keep). No health check: each one would open a session.
- **Memory, measured** (2026-12-04, Vlad Antonenko, 8 min, bring up): about **1.4 GB** in the Linux image (Docker,
  2 GB limit: fine), **2.6 GB** on the Mac (`/usr/bin/time -l`), far above the 400–700 MB guessed. The Mac masters 2
  at a time (`MASTER_WORKERS`): up to 5 GB of 8. Lowering it (decoding fewer copies in the timing check) is an open
  point, not done.

### Demo: the first visit after a wake-up (owner, 2026-12-10)
- **Measured** (machine stopped by hand, then one visit): 72 s before the first byte. Machine started in 1 s, Python
  in 6 s (scipy read from a cold disk), then **65 s making the visitor's session**. The next new visitors: 0.05 s.
- **Why**: Fly's root disk is an overlayfs (the image read-only, a writable layer over it). A hard link to a file of
  the image first copies the whole file into the writable layer ("copy up",
  https://docs.kernel.org/filesystems/overlayfs.html): the first session copied the 820 MB library. A stop wipes the
  writable layer, so the first visitor after every wake-up paid it again.
- **Chosen: symlinks** instead of hard links: nothing copied. Writes never go through the link (a new file, then
  `os.replace` swaps the link itself); the originals stay read-only (0444). The backup path now resolves the folder
  only, not the file (`master.backup_path`, `replace.replaced_path`): resolving a link gave the original's path at
  mastering and the session's at Undo ("no backup"). For a plain file the path is unchanged, so earlier backups
  are still found.
- **Not chosen**: making the session at startup (the 820 MB copy stays, a visitor arriving during it still waits); a
  Fly volume (deploys get harder for the same result); `suspend` (needs the swap gone; worth a look later for the
  7 s left).
- **Job bar in the demo**: says that visitors take turns, one job at a time on the machine (2 GB).
- **Measured after deploying the symlinks**: the page in 7.5 s, but the first opening of a crate took 19 s (House,
  13 tracks), and the first click on a track 5.7 s (WAV) or 1.2 s (MP3) before its waveform showed. The sound itself
  starts at once (streamed). Both were hidden before inside the 65 s copy.
  - **Opening a crate**: `tags.read_masterz` read whole files to find a tag of a few KB. `tags.read_tag_file` reads
    only the tag (ID3 header gives its size; in a WAV/AIFF, seeks from chunk header to chunk header). Same result as
    reading the whole file (tested on MP3, WAV, AIFF). Helps the app on a library of WAVs too.
  - **Waveforms made at build time** (owner's idea was loading tracks in the background, greyed until ready, with
    the job bar showing it; not chosen: the machine has one shared CPU, every new visitor would decode 35 tracks,
    competing with others' masters, for a result every visitor shares). `masterz demo build` writes
    `demo/library/waveforms/<track>.json` (one per track, ~400 KB: a click reads only its own); the server serves it
    while the track is still a link to the original (`demo.built_waveform`). A mastered track's waveform is made on
    the click, as in the app. The computation moved to `measure.waveform` so the build can use it.

### Demo, phase 2 dropped; the demo's URL (owner, 2026-12-07)

- **No "drop a track" in the demo.** It needs upload limits, ffmpeg on strangers' files and cleaning up after them, for
  a showcase meant to be seen, not used. The demo stays the 24-track library; Add, Replace and the Folders tab stay
  **visible and greyed, each with a tooltip saying what it does** (built in lot 2). Supersedes "mode 2" of the
  Showcase section above.
- **The URL**: a Fly app can't be renamed. The first deploy got `masterz-demo-calm-canyon-3160` (the plain name was
  already in the owner's account, created and never deployed). The demo moves to **`masterz-demo`**
  (https://masterz-demo.fly.dev): `fly.toml`, `DEMO_URL`, then the old app is deleted.
- **"Download on GitHub" and the repo link** wait for step 9: the repo is private, the link would be a 404. Shown since
  2026-12-22, the repo being public.


### Panel, changelog, demo: second screen review (owner, 2026-12-07)

- **Three tabs, not five** (we had never agreed on five): **Settings** (mastering, quality, folders), **How to read**
  (the guide, then about: masterz, how it works, BeastUI, and the demo's tracks in a fold), **Changelog**. The drawer is
  490 px wide (was 460): the guide and the changelog are dense.
- **Light/dark in the top bar** (`ThemeSwitch.tsx`: system, light, dark as three icons, each with a tooltip), and no
  longer in Settings. It sits under the open drawer, like the settings button.
- **Changelog as folds**: one per version (version, date), the newest open. Inside: Features, Interface, Fixes, in that
  order (what you gain first). `CHANGELOG.md` carries the `###` groups; the app reads them. No button to reopen
  "What's new": a modal that can be re-triggered felt out of place. Native `<details>`: BeastUI has no accordion yet.
- **Welcome modals**: the demo's and "What's new" share one width (600 px); the pictures stay, as 280 px thumbnails.
  The modal body gets the same space above and below locally, until BeastUI issue #25 (padding lives in the modal).
- **Replace only on a poor file**: low bitrate or missing treble (`low-bitrate`, `fake-quality`). Not on `clipped` or
  `dense` (not file-quality problems). Always visible there, no more "on hover" Replace elsewhere.
- **Table**: tooltips on the Loudness and Punch headers; hover on the loudness line says where the track is, where it
  goes, and the target range; the open row has the same space left and right; the row below no longer shows its line
  before the open row has folded away.
- **Demo: 35 tracks** (was 24; 11 of the first build's tracks are back, with their licences). Each in 1, 2 or 3
  crates (10 / 17 / 8). 7 flagged poor: 5 MP3 (Replace greyed, with its reason) and 2 lossless-container fakes.
- **Add's tooltip** no longer says it masters (the code does master a new file, but the toolbar's Master is the
  owner's mental model): "Checks a download, names it Artist - Title in caps and puts it in the crate."
- **Notes** (per crate): still lot 3, after v0.3.0; a note under the crate's title rather than a floating window.
- **Tracks mastered at once** (owner, 2026-12-07): a setting (1 to 4, 2 by default, about 1 GB each) in Settings >
  Mastering, read when a job starts. The hosted demo is always 1 (2 GB machine, one shared vCPU): the field is greyed
  there. Jobs are per visitor session, so several visitors can still master at the same time on the machine.
- **Section titles** are lowercase like the theme's labels, 21 px; sentences (hints, tooltips) keep their capital.
  Sections that aren't in the demo (Adding tracks, Folders) say so in a tag beside their title.
- **Folds** open like a table row's detail (`Fold.tsx`, the same `.mz-reveal`). BeastUI #26: one rule for the side of
  the sort arrow (or a prop of `SortHeader`).
- **Type scale one pixel up, rows of 35 px** (owner, 2026-12-07): the app read a little small, 110 % browser zoom looked
  right. Body 14 → 15 px, every `--b-font-size-0` to `-4` plus 1, `--b-size-row` 35. A system change kept as one block of
  token overrides at the top of `app.css`, until BeastUI's tool theme has it (issue to log, then remove the block).

## Rekordbox support, a future feature (owner, 2026-12-03)

- For **Rekordbox-only users** who install Masterz from GitHub, not for the owner's Serato → Rekordbox flow: one
  library at a time, a switch between Serato and Rekordbox, each with its specifics.
- **Writing to a playlist decides it**: test first, by hand (a scratch script on a test playlist), then build. If it
  can't be done safely, find another way or drop Rekordbox support.
- Research, findings and the test plan: `docs/REKORDBOX.md`.

## Serato open, Serato closed (owner, 2026-12-14)

- **Serato open blocks the app**: a dialog that can't be closed (no button; Escape and the backdrop do nothing) over
  the whole app: "Serato is open: close it to use Masterz". The server checks every second (`SeratoWatch` in
  `server.py`); `/api/state` says what it saw, so there is never a moment with the app between Serato closed and the
  reading. Not on the welcome screen, not in the demo. Adding tracks with Serato open is no longer possible (it used
  to wait for "when Serato closes"; tracks already waiting go into their crate once it's closed).
- **A mastering job stops at once** when Serato opens (owner): tracks not started are dropped, a track being made
  stops just before it writes (nothing written, `master_track` checks again), an undo stops before the next track.
  The stopped tracks show "stopped: Serato was opened".
- **Serato closed: the library is read again** before the app comes back: the dialog says "Reading the library
  again" with a bar. Only tracks measured before whose file changed: found again by their audio, or measured again if
  their audio really changed. Then the crates and the open list are reloaded.
- **Moving a track between crates doesn't measure it again** (owner): Serato rewrites a track's tags (cues, play
  count, analysis), mostly when it quits; its date changed, so the cache (path, size, date) missed it and ffmpeg ran
  again: 92 of 1,806 tracks had been measured twice with the same result. Each measurement now keeps an **audio id**
  (`report.audio_id`): the audio's length and 8 pieces of 8 KB spread over it, tags left out (ID3v2 at the start,
  ID3v1 and APE at the end; the `data`/`SSND` chunk of a WAV/AIFF). 2.3 ms a file. A track missing from the cache
  under its new key is looked for by its audio id (`report.heal`) when a crate opens, before analysis, and after
  Serato closes. A mastered or replaced file has new audio: measured again. FLAC/M4A have no id (measured as before).
  Older measurements get their id in the background when the app starts, if the file hasn't changed since.
- The dialog is built by hand on BeastUI's `b-modal` classes (`web/src/SeratoGate.tsx`): BeastUI's `Modal` always
  closes. Logged as BeastUI #31 (a `dismissible={false}` option).

## Job queue, adding fixes (owner, 2026-12-14)

- **Jobs queue up** (owner, option A): mastering, restoring, replacing and adding are never refused because another job
  runs; they wait their turn, one runs at a time (memory on an 8 GB Mac), the next starts as the one before ends
  (`server.py`: `queues`, `work_through`). Other crates can be mastered or added to meanwhile; buttons are no longer
  greyed by a job. A track a job running or waiting will still work on can't be asked for twice (409 "already in the
  queue"); its row reads "Waiting". A job waiting can be taken out (`DELETE /api/job/<id>`, no button yet). The bar
  at the bottom says what comes next ("then mastering 3 in House"). `/api/job` gives the job running (or the last
  one), the queue and the last 10 that ended, so the app shows every job's failures even if two end between looks.
  Settings are read when a job's turn comes, not when it's asked for.
- **Serato and the queue** (agreed with the Serato-modal work): Serato opened stops the running job (as above); the
  jobs waiting that write tracks (master, undo, replace) wait while Serato is open or the library is being read again.
- **Adding shows only the line under its crate** (owner): no veil over the crate, no bar at the bottom; the new rows
  come in one by one, failures come as notifications.
- **An open track closes when it leaves the screen** (owner): another crate, another filter, or its status moved it
  out of the list (mastered from "to do"): it doesn't come back open.
- **A lossless download mastered in one pass read "settings changed" right away** (bug): its Masterz tag had no
  recipe (aim, budget), so it was judged on its result alone, and a bring-up that stopped short of the range (limiting
  budget reached: Humble B Flat – Sweet Sweetness −14.5 → −12.4) looked stale, with Master greyed (no original kept to
  start from). The recipe is now written; tags written by an add before that (they have `from`) are never stale.
  Master's tooltip says when checked tracks can't be made again.
- **The download goes to the Trash, the file only** (owner): the exact file picked in the Mac's dialog, when it is in
  Downloads (subfolders too: an album unzipped there) or Soulseek's downloads, never elsewhere (a file picked from the
  library stays). Its folder stays in Downloads. Dropped files are still found by name and bytes, in Downloads'
  subfolders too. (Soulseek's empty folders still go, as decided on 2026-11-19.)
- **Add tracks opens where the last file was picked** (owner), or the nearest folder above it still there
  (`reports/last_pick.txt`); the first time, Soulseek's downloads or Downloads.
- **Adding measures once** (2026-12-14): the check's measurement is reused by the add, and a copied file isn't measured
  again (tags don't change a measurement). Timed on Derek Carr – Grace (7 min): MP3 47.7 s, FLAC 77.5 s before; 5
  measurements of 2.6 s each, 2 of them saved for each.
- **The lossless original is kept** (owner, option A): a lossless download (FLAC, WAV, ALAC) added as MP3 and mastered
  in one pass is kept in the backup folder, beside where an MP3's backup would be (`X.mp3.flac`). **Redo** (settings
  changed) decodes it, masters with the new settings and encodes once; **Undo** encodes it again without mastering.
  Either way the MP3's tag is kept byte for byte (cues, play count…), only the Masterz mark and Serato's auto-gain
  change, and the timing is checked against the current file before it's replaced (`master.from_lossless`).
  **Before/After** plays it. An MP3 is never encoded twice. About 30–60 MB per track. Tracks added before 2026-12-14
  have none (their download went to the Trash).
- **Limiter ceiling −1.7 dBTP before encoding** (owner, was −1.3): on 8 of the owner's bring-ups, the MP3 encode
  raised the peaks by 0.3–0.6 dB (−0.9 to −0.7 dBTP), so 7 of 8 went through the limiter and the encode a second
  time, lower. Starting at −1.7 gives about what the second pass gave, in one pass. Measured on Derek Carr – Grace added
  as MP3: 47.7 s → 22.5 s (with the measurements saved above), −13.2 → −13.3 LUFS. A track that passed at −1.3 ends ~0.3 dB quieter. The check on the finished file
  (−1 dBTP, redone lower if over) stays.

## Release v0.3.0 (owner, 2026-12-14)

- **v0.3.0, not v0.2.1**: the work since v0.2.0 adds features, so SemVer makes it a minor. The home dashboard, planned
  as v0.3.0, moves to **v0.4.0**.
- **Released before the Serato test** of the Serato gate (owner): it stays an open point in STATUS.
- **What's new**: text only, no pictures (four notes: Serato gate, queue, lossless original, one pass).
- The changelog gets a **Speed** section, between Interface and Fixes (the app's changelog tab shows it).
- A **GitHub release** for v0.3.0, with its changelog entry (v0.2.0 has none, left as is).

## Row action in the status cell (owner, 2026-12-18, issues #3 and #5)

- **One place for Replace and Undo**: a button over the end of the status cell, shown on the row's hover **and** on
  keyboard focus, the same drawing for both. Replace for a file to re-download (`low-bitrate`, `fake-quality`), Undo
  for a mastered or replaced one; a file is one or the other, never both. The status stays visible under it (red
  diamond, "re-download"). **Reverses "Replace always visible" (2026-12-07)**.
- The actions column is gone: its width depended on what the rows held, so it moved the columns (and the Track
  column that takes the room left) with every filter. **Every column has its own fixed width** (owner, 2026-12-18),
  measured in Chrome over the demo's crates (identical in all): select 48 px, Crates 76, File 168, Loudness 92, line 106,
  Punch 48, Status 224; Track alone takes the room left.
- BeastUI's table has no per-column width (only `data-grow`): widths are set here in `app.css`. Owner (2026-12-18): no
  BeastUI issue for it.
- **Replace on every "re-download" row**, `clipped` included (owner, 2026-12-18): the button follows the status, so a
  row that asks for a new copy always offers to put it in. Reverses "not on `clipped` or `dense`" (2026-12-07); `dense`
  is not a re-download flag, so it still has none.

## Flagged tracks mastered anyway (owner, 2026-12-19)

- Why: Planetary Assault Systems – Gruve, bought on Bandcamp (can't get more official), was on the re-download list as
  **clipped** (32,807 overs a minute, −7.3 LUFS, +1.4 dBTP). Mastered by hand (−3 dB with mp3gain): 0 overs, −10.3
  LUFS, −1.6 dBTP. Its overs were only in the decoder's output: an MP3 stores frames, not samples, and a hot master
  decodes past 0 dBFS. Lowering the frames' gain brings them back. Same for Saeed & Palash – Losing Control (Soulseek):
  6,006 overs a minute → 0.4 at −1.5 dB.
- **Rule** (`classify.fixed_by_turn_down`): an **MP3 to turn down** that is flagged `clipped` is not on the re-download
  list. The flag stays shown (quietly: its tooltip says turning down fixes it), the track is mastered like any other,
  and Add takes it without "Add anyway". Not for a bring-up (the overs would stay, then the limiter) nor a WAV/AIFF
  (its overs are cut in the file). Any turn-down qualifies, not only one bringing the highest sample under 0 dB:
  mp3gain can't make the file worse, and the new measure still shows "clipped" if too many overs stay.
- **Master anyway** (owner): in the open row of a track on the re-download list that would be brought up or turned
  down, a secondary button masters it as it is; its tooltip says why it's flagged and that a better copy is still worth
  finding. One track at a time, by choice: no setting to master the whole list (a real 128k or fake 320 is better
  replaced). The tag records `"forced": true`, so a change of settings masters it again instead of only putting the
  original back.
- **The source's quality is kept** (owner, 2026-12-22): brought up, a 128k MP3 is re-encoded at 320k and would pass for a
  real one. The tag also records `"source": "MP3 128k"`, and the row shows **From 128k** (warning) next to "MP3 320k".
  Only when the file's quality label changes; a turned-down MP3 keeps its bitrate, so its own "low quality" tag. Set
  aside: merging without a trace, and keeping the button for `clipped` tracks only.

## Git workflow, CI and release (owner, 2026-12-21)

Copied from BeastUI (its ruleset, its CI, its PR habits), adapted to a Python app that isn't published to a registry.

- **Repo public** (step 9): a ruleset on `main` is free only on a public repo (GitHub answered 403 on the private one).
- **Ruleset "Protect main"**, as BeastUI: PR required (0 approvals: solo), required check `checks`, no force-push, no
  deletion, repository admin can bypass. **Squash merge only**, PR title as the commit message, branch deleted after
  merge, auto-merge allowed.
- **Branches and PRs**: branch `type/slug`, draft PR. Since 2026-12-22 (owner) the agent handles commits, pushes, PRs, CI
  and merges alone once the plan is approved; it still asks for design decisions, Serato tests, releases, deploys and
  deletions. Replaces "owner's go before every commit, push and merge" (2026-12-21).
- **CI**: one workflow, one job `checks`, on every push: pytest (ffmpeg and mp3gain installed, as in the Dockerfile),
  then the web's `tsc` + build. Actions pinned by commit SHA, `contents: read`, newer push cancels the older run.
  Not copied from BeastUI: axe, contrast, screenshots and size budgets (they test a component library); lint (BeastUI
  put it off too, and nobody asked).
- **Release**: kept by hand, as in `v0.1.0`–`v0.3.0`: `CHANGELOG.md` is written for users, which is what Changesets
  would give, without a Node tool in a Python repo. Added: a tag `vX.Y.Z` makes the GitHub release from the changelog
  section (`release.yml`), and fails if `pyproject.toml` has another version. The checklist is in `CLAUDE.md`.
  - **Set aside: Changesets** (made for npm packages; Masterz publishes nothing) and **release-please** (changelog
    generated from commit messages, which are written for history, not for users; doesn't update `uv.lock`).

## Formats audit (2026-12-22)

Every format was run through Add, Master and Replace on synthetic files, ahead of #19 and #21. Fixed:
- **AIFF tags nobody could read**: the ID3 chunk of an AIFF is named `ID3 `, in capitals
  ([mutagen](https://mutagen.readthedocs.io/en/latest/api/aiff.html) and ffmpeg look for exactly that); Masterz wrote
  `id3 `, the WAV spelling, when the file had none (every FLAC/WAV/ALAC added as AIFF). An older file is repaired the
  next time Masterz writes its tag. Not checked in Serato.
- **Tags lost on Add**: a WAV tagged only in its INFO chunk (now copied to ID3 too), the album of an Ogg or Opus file.
- **16-bit stays 16-bit** when a FLAC or ALAC becomes WAV/AIFF (was 24-bit: 50% bigger for nothing).
- **Mono WAV/AIFF and little-endian AIFF** (AIFC "sowt") are mastered, in the format they came in.
- **A mono file is read at its own level**: ffmpeg's `-ac 2` lowers mono by 3 dB, so its loudness and peaks read 3 dB
  low. It's now copied to both sides, as a mixer plays it. Mono tracks already measured keep their old value until
  they are measured again; mastering one decodes it at the right level, so its ceiling is right either way.

## Added tracks are to do, not mastered (owner, 2026-12-22)

Replaces "mastered like any track" and "one encode" at add (2026-11-19).
- **Add only adds**: the download is copied in its own format, named, put in capitals, and shows as **to do** if its
  loudness needs it. Master does the rest when the user wants.
- **Another format than the one aimed for** (Settings > Quality): the status says so ("Bring up, to MP3", "Convert to
  MP3" when only the format changes) and **Master converts it**, in the same go. To MP3 it's still one encode, the
  mastering applied before.
- **Held out of Serato until then** (option A): Serato links cues, play count and crates to the file's path, extension
  included, so a FLAC converted after Serato saw it would be a missing file. The track waits in `pending_crates.json`
  with `becomes`; its row is greyed, with a legend above the table. Set aside: never converting (no MP3 target any
  more), and converting tracks Serato knows (cues lost, crates to rewrite).
- **Keep as FLAC / AIFF / WAV…** on the row: not converted, into Serato as it is, for good.
- **A file on the re-download list, added anyway**, isn't converted: it goes into Serato as it is.
- **What it was made from**: to MP3, the original goes to the backup folder whatever its format (redo and undo start
  from it); to WAV or AIFF, to the Trash (same audio, and mastering keeps its own backup).

## The open row, redone (owner, 2026-12-23)

Replaces "Open row, option A" (2026-12-07). Settled on a mockup with every case: [the open row](https://claude.ai/artifact/Wgpoagrm5JyVKwD6gJS3u3)
(private page). Player and Replace share the same parts (`RowParts.tsx`).
- **One block**: the row and its inside have the same ground. Lines above and below the parts, none on the sides, lined
  up with the row's chevron.
- **First line**: Play as a round icon, Before / After as a pill as tall as Play (the player's own: BeastUI's segmented
  control stays square elsewhere), **what the track is in plain words** (`verdict.ts`), then the actions. While Before
  plays, the words say so. Gone: the times above the waveform and "click to move it, pinch to zoom" (now in How to
  read). "Whole track" is an icon, there only once zoomed.
- **Waveform coloured by its lows, mids and highs** (under 200 Hz, up to 2.5 kHz, above), palette "Minuit": navy, teal,
  peach. No red nor amber, which mean a problem and the target. Set aside: palettes in red (Terre) or one hue (Bois).
  The decode goes from 8 to 32 kHz, since the highs weren't in it, and ffmpeg splits the bands: 0.42 s instead of
  0.35 s for 7 minutes. The part Play doesn't play is faded.
- **Excerpt: 30 s** (was 45), about 16 bars at house tempo.
- **Figures in cells**; in colour only the loudness when out of the range (amber) and the treble that stops early (red).
- **Undo says what it undoes**: "Undo mastering", then "Undo replace"; also on the closed row.
- **Replace**: also among the open row's actions. While the new copy is checked, the drop zone keeps its place with the
  file's name and a moving bar, and the cells where the results land are skeletons.
- Set aside (owner): Before / After at the same volume, the limiter's work shown on the waveform, Serato's cues.
- **Seen on the way, not changed**: "bring up +4.0" is the way to the range, not what mastering will reach. Gregory
  Teck – Patience gains 0.6 dB: its limiting budget stops it.

## The "#" column (owner, 2026-12-23)
- "#" is a track's place in the crate file, taken to be Serato's "#" (to check against Serato). It is the table's base
  order: no arrow then (a small one, on its right, only when reversed), and it keeps its number when the list is filtered or sorted.
- A parent crate numbers straight through its subcrates, in the order shown; those numbers aren't Serato's.
- A track still waiting to go into its crate has no number and comes last.
- No chevron on the rows, so the names line up with the "Track" header (replaces the chevron of 2026-12-07). The
  name is still BeastUI's `b-table-open` button, its drawing hidden here; an open row shows by its tint and panel.
- The open row's panel has the rows' margins on both sides (24 px), no longer indented to the names (replaces
  2026-12-07).
- A hairline separates the open row from its panel, on the same margins.
- Before/After: two halves of one width, the pill slides between them.
