# Decisions

Log of technical and design decisions. Newest entries at the bottom of each section.

## Context (2026-11-10)

- Local web app that masters the owner's DJ tracks so they play at the same loudness, **without killing the dynamics**,
  and leaves already-mastered tracks alone.
- Owner's flow: Serato DJ Pro → Rekordbox → USB drive. Masterz sits before Serato's export: master in place, then
  Rekordbox imports (re-analyse in Rekordbox any track it had already analysed).
- Library (2026-11-10): ~2,700 tracks in Serato, 93% MP3 (mostly 320k, some 128k/192k and ~256k VBR), the rest
  WAV, FLAC, AIFF, M4A. Mostly house, disco, edits.
- Runs on the owner's Mac only (M1, 8 GB). Private repo.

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
- **Target −9 LUFS** (owner, 2026-11-10). Reference track: *Vince Watson – Bubbles (2023 Remaster)* (−8.7 LUFS,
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
  - "squashed" (peak-to-loudness under 7 dB) is shown but doesn't send a track to the list.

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
