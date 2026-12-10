# Rekordbox support (future feature)

Research done 2026-12-03, not built. Pick it up from **Next step** at the bottom.

## Goal (owner, 2026-12-03)

- **A Rekordbox-only workflow for Rekordbox users**, not the owner's Serato → Rekordbox flow: someone who installs
  Masterz from GitHub and only uses Rekordbox can connect their Rekordbox library, master its tracks and add tracks to
  its playlists.
- The same app for both: one library connected at a time, a switch between Serato and Rekordbox, each with its own
  specifics.
- **Writing to a playlist is the key question.** If it turns out impossible or too risky, find another way (see
  "Writing" below) or drop Rekordbox support.
- Step by step: test first, by hand, then build.

## What Rekordbox stores, and where

Rekordbox keeps nothing of its own in the music file, unlike Serato (cues, beatgrid, auto-gain in ID3 GEOB frames).

- **`~/Library/Pioneer/rekordbox/master.db`**: tracks (`djmdContent`), playlists and folders (`djmdPlaylist`), tracks in
  a playlist (`djmdSongPlaylist`), cues (`djmdCue`, `InMsec` in ms), gain (`djmdMixerParam`: `GainHigh`/`GainLow`, a
  float32 split in two 16-bit halves, linear; "the auto-gain value shown in the grid edit panel"), play count
  (`DJPlayCount`). A SQLite file encrypted with **SQLCipher**.
  ([db format](https://pyrekordbox.readthedocs.io/en/stable/formats/db6.html))
- `djmdContent` per track: `FolderPath` (**absolute path**, Serato's are relative to the drive root), `FileSize`,
  `BitRate`, `SampleRate`, `Length` (s), `FileType` (mp3=1, wav=11, aiff=12, flac=5…), `AnalysisDataPath`. No
  hash of the audio.
- **Analysis files (ANLZ)**: `share/PIONEER/USBANLZ/<…>/ANLZ0000.DAT/.EXT/.2EX` next to the database: beatgrid (PQTZ),
  waveforms (PWAV, PWV2–7), cues again (PCOB, PCO2), song structure. Times in ms.
  ([ANLZ format](https://pyrekordbox.readthedocs.io/en/latest/formats/anlz.html))
- `masterPlaylists6.xml` next to the database lists the playlists too (kept in step by pyrekordbox).
- **Rekordbox XML** (official, documented by Pioneer): a full export/import of the collection and playlists; cues as
  `POSITION_MARK` with `Start` in seconds. ([XML format](https://pyrekordbox.readthedocs.io/en/latest/formats/xml.html))
- Process name: `rekordbox` (`pgrep -x rekordbox`).
- USB: Rekordbox exports copies of the files plus its device library. CDJ-3000X and newer only read the new
  **OneLibrary** format ([FAQ](https://rekordbox.com/en/support/faq/onelibrary-7)). Masterz doesn't touch the USB:
  master before exporting.

## Checked on the owner's work Mac (2026-12-03)

- Rekordbox **7.2.17** installed.
- **Reading works**: a copy of `master.db` (+ `-wal`, `-shm`) opened with
  [pyrekordbox](https://pyrekordbox.readthedocs.io/en/latest/quickstart.html) **0.5.0** (`MasterDatabase`; the old
  `Rekordbox6Database` name is deprecated). The key comes with the library; `sqlcipher3-wheels` built without trouble
  on the M1 (`uv run --with pyrekordbox`). That library only held Pioneer's sample sounds and one test playlist.
- pyrekordbox's write API (read in its source, not tried yet):
  - `add_content(path)`: a new track in the collection (refuses a path already there);
  - `create_playlist(name)`, `add_to_playlist(playlist, content)` (at the end by default);
  - `commit()` **refuses while Rekordbox is running** and bumps the update counters (`rb_local_usn`, the database's
    "local update count") that Rekordbox uses to track changes.
- Risk: pyrekordbox is reverse-engineered, not Pioneer's. The key changed once already: key extraction broke with
  Rekordbox 6.6.5 ([changes](https://pyrekordbox.readthedocs.io/en/stable/development/changes.html)). Pin the version.

## Mastering in place with Rekordbox

- **Cues and beatgrid stay right** as long as the timing is identical, which Masterz already guarantees (both MP3
  decoding modes checked). That also covers the known
  [26 ms shift](https://community.algoriddim.com/t/26ms-shift-issue-when-converting-cues-loops-between-softwares/39259)
  between apps, which comes from the MP3 encoder header (LAME/Xing): we keep the original's header convention.
- **Become stale**: the waveform (ANLZ), the auto-gain (in the database, not the file), `FileSize` in the database.
- **Unknown, to test**: whether Rekordbox notices the change by itself, and whether "Re-analyze" keeps cues and grid.
  Forums report stale waveforms and sizes after a file is replaced
  ([example](https://forums.pioneerdj.com/hc/fr/community/posts/203071189-Track-file-sizes-don-t-update-when-the-source-file-is-changed)).
  The test decides between "tell the user to re-analyse these tracks" and writing gain/size to the database.
- Serato's auto-gain in the tag stays updated: harmless, and right if the same files are also in Serato.

## Writing: two ways

| | `master.db` through pyrekordbox | Rekordbox XML (official) |
|---|---|---|
| Read playlists | Direct, always current | The user exports the XML each time |
| Add a track to a playlist | Possible, unofficial: Rekordbox closed, backup first | Rekordbox reads it in "Imported Library"; the user drags the track over by hand |
| Risk | Pioneer may change the encryption or the schema | None: documented format |

Recommendation (2026-12-03): **read `master.db`**; for writing, decide after the test. Same care as Serato's crates:
only append, backup of the whole `~/Library/Pioneer/rekordbox` folder first, Rekordbox closed, read back after.
Also check whether **cloud library sync** could push the old database back over our writes.

Smart playlists (filled by rules): shown read-only, no Add button.

## Plan (to discuss again before building)

**Step 0, the test** (by hand, no app code; a scratch script):
1. Owner: copy 4 MP3s into `~/Music/Masterz test` (copies). In Rekordbox, import 3 of them (not the 4th), let them
   analyse, make a playlist `Masterz test` with the 3, set a hot cue A on a clear beat and a memory cue on each, note
   the times. Close Rekordbox. Say whether cloud sync is on.
2. Backup of the whole `~/Library/Pioneer/rekordbox` folder; read the starting state (cues, gain, sizes).
3. **Write test** (owner's go first): add one of the 3 to the playlist again or to a new one, and add the 4th file to
   the collection and the playlist. Owner opens Rekordbox: playlist shown, track playable, analysed on load, nothing
   else changed, no warning.
4. **Mastering test** (owner's go first): master the 3 in place. Owner opens Rekordbox: cues, grid, waveform, gain,
   length and bitrate shown; then Re-analyze and check cues and grid again. Compare the database before and after.

**Step 1, server**: a common library interface (`library.py`: tree of crates/playlists, tracks of one, scan and
inspect, app running, can append, append); `serato.py` implements it unchanged; new `rekordbox.py`; `folders.py`
keeps `library: {kind, path}` (the old `serato` setting migrated); `server.py`, `master.py`, `replace.py`, `add.py`,
`cli.py` go through the connected library; `/api/state` returns `app: {kind, name, running}`. Measurement cache is by
path: shared by both.

**Step 2, UI**: the welcome screen finds Serato and Rekordbox and offers both as two big cards (decided on the mockup,
2026-11-27); the same choice in Settings > Folders with a confirmation. Words follow the app ("crate" / "playlist",
"Serato open" / "Rekordbox open"). Rekordbox specifics: "re-analyse in Rekordbox" list after mastering (if the test
says so), smart playlists marked. BeastUI: the app switch is an app change; the two choice cards may be a system
change (offer a BeastUI issue).

**Step 3**: add to a Rekordbox playlist, the way the test picked.

## Next step

Step 0.1 on a Mac with Rekordbox and a few MP3s (the owner's work Mac has both), then steps 0.2–0.4 here.
