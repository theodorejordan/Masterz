"""Add a downloaded track to a crate (owner, 2026-11-19): pick the file in the app, Masterz does the rest.

1. `check`: what the file is (quality, re-download flags, already in the library?). Reads only, so the owner hears
   right away that a copy is bad and downloads another one.
2. `add_track`: the file goes to the add folder (settings) as "Artist - Title" (from its tags), title and artist in capitals
   (the owner's Serato convention), in its own format and not mastered: it shows as to do (owner, 2026-12-22). The
   download left in ~/Downloads goes to the Trash.
   Not in the format aimed for (MP3 320k by default; lossy downloads always MP3)? It's held out of Serato until Master
   converts it (`convert`: to MP3 in one encode, its mastering applied before) or the user keeps its format (`release`).
3. The crate: `append_to_crate` adds one entry at the end of Serato's `.crate` file, after a backup of it, and only
   while Serato is closed (it rewrites crates when it quits). With Serato open, the track waits in
   `reports/pending_crates.json` and `apply_pending` adds it as soon as Serato is closed.
   Nothing in a crate is ever changed or removed, and Serato's database is never touched.

Converting is only safe before Serato knows the file: it links cues, play count and crates to the path.
"""

import json
import os
import re
import shutil
import subprocess
import threading
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from masterz import audio_io, folders, serato, tags, workdir
from masterz import master as mastering
from masterz.classify import Rules, classify
from masterz.measure import Measurement, measure
from masterz.report import REPORTS_DIR, cache_key, remember

KEPT = (".mp3", ".wav", ".aif", ".aiff")  # added as they are
CONVERTED = (".flac", ".m4a", ".mp4", ".aac", ".alac", ".ogg", ".opus")  # to MP3 320k: what Serato, Rekordbox and CDJs read best
PENDING_FILE = REPORTS_DIR / "pending_crates.json"
LAST_PICK_FILE = REPORTS_DIR / "last_pick.txt"  # the folder of the last file picked in the Mac's dialog
PENDING_LOCK = threading.Lock()


def pending_file() -> Path:
    return workdir.in_session("reports/pending_crates.json", PENDING_FILE)


class AddError(mastering.MasterzError):
    pass


def crate_backup_dir() -> Path:
    return mastering.backup_dir() / "Crates"


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)  # how Serato writes paths (196 of 198 accented ones in the crates)


# Title and artist in capitals

def split_name(stem: str) -> tuple[str, str]:
    """(artist, title) from "Artist - Title"; ("", stem) without a dash."""
    if " - " in stem:
        artist, title = stem.split(" - ", 1)
        return artist.strip(), title.strip()
    return "", stem.strip()


TRACK_NUMBER = re.compile(r"^\s*(\d{1,3}|[A-Da-d]\d{1,2})\s*[-._)]\s+")  # "01 - ", "A1. ", "3) "
JUNK = re.compile(r"\s*[\[(]\s*(free\s*(download|dl)?|out now|\d{3}\s*(k|kbps)?|bandcamp|preview)\s*[\])]", re.I)


def clean_names(artist: str, title: str) -> tuple[str, str]:
    """Track numbers, "[Free Download]"-like brackets and the artist repeated in the title removed
    ("Sub Basics" / "Sub Basics - Corners" → "Corners"). Real versions, like "(Original Mix)", stay."""
    artist = " ".join(JUNK.sub("", artist).split())
    title = " ".join(JUNK.sub("", TRACK_NUMBER.sub("", title)).split())
    if artist and title.casefold().startswith(artist.casefold() + " - "):
        title = title[len(artist) + 3 :].strip()
    return artist, title


def file_name(artist: str, title: str) -> str:
    """"Artist - Title", without the characters macOS and USB sticks dislike."""
    name = f"{artist} - {title}" if artist else title
    name = name.replace("/", "-").replace(":", " ").replace("\\", "-")
    return " ".join(re.sub(r'[<>"|?*\x00-\x1f]', "", name).split()).strip(". ")


def _text(frame: tags.Frame | None) -> str:
    if not frame or not frame.data:
        return ""
    enc, raw = frame.data[0], frame.data[1:]
    codec = {0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(enc, "latin-1")
    try:
        text = raw.decode(codec)
    except UnicodeDecodeError:
        return ""
    return " / ".join(v for v in text.split("\x00") if v.strip()).strip()


def _text_frame(fid: str, text: str) -> tags.Frame:
    return tags.Frame(fid, b"\x00\x00", b"\x01" + text.encode("utf-16") + b"\x00\x00")  # UTF-16 with BOM: v2.3 and v2.4


def probe_tags(path: Path) -> tuple[dict[str, str], bool]:
    """(the tags ffmpeg finds, by lowercase name, are they on the audio stream?). Ogg and Opus keep them on the stream,
    the other formats on the file."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "format_tags:stream_tags",
                          "-of", "json", str(path)], capture_output=True, text=True)
    info = json.loads(out.stdout or "{}")
    on_file = {k.lower(): v for k, v in info.get("format", {}).get("tags", {}).items()}
    on_stream = {k.lower(): v for s in info.get("streams", []) for k, v in s.get("tags", {}).items()}
    names = {"title", "artist", "album"}
    return (on_stream, True) if not names & on_file.keys() and names & on_stream.keys() else (on_file, False)


def read_names(path: Path, stem: str | None = None) -> tuple[str, str]:
    """(artist, title) from the tag, or from the file name (`stem`, else the path's) where the tag has none."""
    try:
        tag = tags.read_tag(path.read_bytes())
    except tags.TagError:
        tag = None
    artist = _text(tag.get("TPE1")) if tag else ""
    title = _text(tag.get("TIT2")) if tag else ""
    if not tag:  # ID3v2.2 and the like: mutagen reads them
        from mutagen import File

        f = File(path, easy=True)
        if f and f.tags:
            artist, title = ", ".join(f.tags.get("artist", [])), " ".join(f.tags.get("title", []))
    if not (artist and title):  # a WAV's own tags (its INFO chunk): ffmpeg reads them
        known = probe_tags(path)[0]
        artist, title = artist or known.get("artist", ""), title or known.get("title", "")
    name_artist, name_title = split_name(TRACK_NUMBER.sub("", stem or path.stem))
    return artist or name_artist, title or name_title


def caps(path: Path, stem: str | None = None, names: tuple[str, str] | None = None) -> tuple[str, str]:
    """Title and artist in capitals (`names`, else read and cleaned), every other tag frame kept byte for byte.
    (artist, title) written. `stem`: the file's real name, when `path` is a temporary file."""
    artist, title = (s.upper() for s in (names or clean_names(*read_names(path, stem))))
    data = path.read_bytes()
    try:
        tag = tags.read_tag(data) or tags.Tag(3, [], 0)
    except tags.TagError:  # a tag our byte-level editor doesn't handle: a fresh download, mutagen may rewrite it
        from mutagen.id3 import ID3, TIT2, TPE1

        id3 = ID3(path)
        id3.setall("TIT2", [TIT2(encoding=1, text=title)])
        if artist:
            id3.setall("TPE1", [TPE1(encoding=1, text=artist)])
        id3.save(path, v2_version=3)
        return artist, title
    frames = [f for f in tag.frames if f.fid not in ("TIT2", "TPE1")]
    new = ([_text_frame("TPE1", artist)] if artist else []) + [_text_frame("TIT2", title)]
    path.write_bytes(tags.write_tag(data, tags.Tag(tag.version, new + frames, tag.size)))
    return artist, title


def convert_to_mp3(src: Path, dst: Path) -> None:
    """MP3 320k CBR (LAME), tags and cover art carried over, gapless header written (like the library's MP3s)."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:a:0", "-map", "0:v?", "-c:v", "copy",
                    "-disposition:v", "attached_pic", "-c:a", "libmp3lame", "-b:a", "320k", "-map_metadata", "0",
                    "-id3v2_version", "3", "-f", "mp3", str(dst)], check=True, capture_output=True)


# Formats: what a download becomes (owner, 2026-11-19)

FORMAT_NAMES = {"mp3": "MP3 320k", "aiff": "AIFF", "wav": "WAV"}
ID3_SUFFIXES = (".mp3", ".wav", ".aif", ".aiff")
FORMATS = {"mp3": ".mp3", "aiff": ".aiff", "wav": ".wav"}  # the owner's choice in the app, remembered there
LOSSLESS = ("flac", "alac")


def _with_suffix(path: Path, suffix: str) -> Path:
    return path.with_name(path.name[: len(path.name) - len(path.suffix)] + suffix)


def is_lossless(codec: str) -> bool:
    return codec.startswith("pcm_") or codec in LOSSLESS


def target_suffix(source_suffix: str, codec: str, fmt: str) -> str:
    """A lossless download becomes the format chosen; a lossy one always MP3 (AIFF from an MP3 would only be bigger).
    A download already in the target format keeps its own extension spelling (".aif" stays ".aif")."""
    want = FORMATS.get(fmt, ".mp3") if is_lossless(codec) else ".mp3"
    same = {".mp3": (".mp3",), ".aiff": (".aif", ".aiff"), ".wav": (".wav",)}[want]
    return source_suffix if source_suffix in same else want


def tag_from(source: Path, work: Path) -> bytes:
    """The download's tags (and cover art) as an ID3v2.3 tag, made by ffmpeg from whatever the source holds."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-map", "0:a:0", "-map", "0:v?", "-c:v", "copy",
                    "-disposition:v", "attached_pic", "-t", "0.05", "-c:a", "libmp3lame", "-map_metadata",
                    "0:s:a:0" if probe_tags(source)[1] else "0", "-id3v2_version", "3", "-write_xing", "0", "-f", "mp3", str(work)], check=True, capture_output=True)
    try:
        data = work.read_bytes()
        return data[: audio_io.id3v2_size(data)]
    finally:
        work.unlink(missing_ok=True)


# Checking a download (reads only)

def library_names() -> dict[str, Path]:
    """Every track of the crates by its casefolded file name, without extension: to spot a track added twice."""
    return {nfc(p.stem).casefold(): p for c in serato.list_crates() for p in serato.crate_tracks(c)}


@dataclass
class AddCheck:
    ok: bool
    problem: str | None = None
    name: str = ""  # the file name it will get
    quality: str = ""
    flags: list[str] = field(default_factory=list)
    redownload: bool = False
    duplicate: str | None = None  # a track of the library with the same name
    converted: bool = False  # becomes another format when it's mastered
    lufs: float = 0.0
    duration_s: float = 0.0
    cutoff_khz: float = 0.0  # how high the treble goes: the real quality measure


_measured: dict[str, Measurement] = {}  # incoming files, by cache key: checked, then added, measured once (2026-12-14)


def measure_incoming(incoming: Path) -> Measurement:
    """A dropped or picked file's measurement, kept while the file doesn't change: the check made it, the add reuses it."""
    key = cache_key(incoming)
    if key not in _measured:
        if len(_measured) > 200:
            _measured.clear()
        _measured[key] = measure(incoming)
    return _measured[key]


def plan(incoming: Path, filename: str, fmt: str, folder: Path | None = None,
         rename: bool = True) -> tuple[Path, Measurement]:
    """(where it goes, its measurement). `rename` off: the file keeps the name it came with."""
    p = Path(nfc(filename))
    if p.suffix.lower() not in KEPT + CONVERTED:
        raise AddError(f"{p.suffix or 'this file'} isn't an audio format Masterz handles")
    m = measure_incoming(incoming)
    artist, title = clean_names(*read_names(incoming, p.stem))
    name = file_name(artist, title) if rename else file_name("", p.stem)
    if not name:
        raise AddError("no title in the tag or the file name")
    folder = folder or folders.add_folder()
    if folder is None:
        raise AddError("Choose the folder added tracks go to, in the settings (folders)")
    return folder / (name + target_suffix(p.suffix.lower(), m.codec, fmt)), m


def check(incoming: Path, filename: str, rules: Rules = Rules(), folder: Path | None = None, fmt: str = "mp3") -> AddCheck:
    try:
        dest, m = plan(incoming, filename, fmt, folder, rules.rename_added)
    except AddError as e:
        return AddCheck(False, str(e))
    except Exception:
        return AddCheck(False, "the file can't be decoded")
    for p in (dest, _with_suffix(dest, Path(filename).suffix.lower())):  # as it will be, and as it comes
        if p.exists():
            return AddCheck(False, f"{p.name} is already in {p.parent.name}", p.name)
    v = classify(m, rules)
    same = library_names().get(nfc(dest.stem).casefold())
    return AddCheck(True, None, dest.name, m.quality, v.flags, v.redownload, str(same) if same else None,
                    dest.suffix.lower() != Path(filename).suffix.lower(), m.lufs, m.duration_s, m.cutoff_khz)


# Adding

@dataclass
class Added:
    path: str
    artist: str
    title: str
    message: str  # what was done, in words
    becomes: str | None = None  # the format mastering will convert it to; None: it keeps its own


def source_bits(source: Path) -> int:
    """Bits per sample of a lossless file. FLAC and ALAC say it in `bits_per_raw_sample`, PCM in `bits_per_sample`."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                          "stream=bits_per_raw_sample,bits_per_sample", "-of", "json", str(source)],
                         capture_output=True, text=True, check=True)
    s = json.loads(out.stdout)["streams"][0]
    return int(s.get("bits_per_raw_sample") or 0) or int(s.get("bits_per_sample") or 0) or 24


def to_pcm(source: Path, tmp: Path, suffix: str) -> None:
    """A lossless download as WAV or AIFF (16-bit stays 16, the rest 24-bit), its tags in the file's ID3 chunk."""
    bits = "16" if source_bits(source) <= 16 else "24"
    codec = f"pcm_s{bits}{'be' if suffix in ('.aif', '.aiff') else 'le'}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-map", "0:a:0", "-c:a", codec, "-map_metadata",
                    "-1", "-f", "aiff" if suffix in (".aif", ".aiff") else "wav", str(tmp)], check=True, capture_output=True)
    tag = tags.Tag.parse(tag_from(source, tmp.with_name(tmp.name + ".tag")))
    tmp.write_bytes(tags.write_tag(tmp.read_bytes(), tag))


def carry_info_tags(source: Path, tmp: Path) -> None:
    """A WAV tagged only in its INFO chunk gets the same tags as ID3, which is what Serato and Rekordbox read."""
    data = tmp.read_bytes()
    if data[:4] != b"RIFF" or tags._find_chunk(data) or not probe_tags(source)[0].keys() & {"title", "artist", "album"}:
        return
    tag = tags.Tag.parse(tag_from(source, tmp.with_name(tmp.name + ".tag")))
    tmp.write_bytes(tags.write_tag(data, tag))


def caps_any(path: Path, names: tuple[str, str]) -> None:
    """`caps` for a file that isn't tagged in ID3 (FLAC, M4A, Ogg, Opus): a fresh copy of a download, mutagen writes it.
    A bare .aac holds no tags: its names come from the file name when it's converted."""
    if path.suffix.lower() in ID3_SUFFIXES:
        caps(path, names=names)
        return
    from mutagen import File, MutagenError

    try:
        f = File(path, easy=True)
        if f is None:
            return
        if f.tags is None:
            f.add_tags()
        if names[0]:
            f["artist"] = [names[0].upper()]
        f["title"] = [names[1].upper()]
        f.save()
    except (MutagenError, NotImplementedError, KeyError, TypeError):
        return  # the names are still in the file name


def add_track(incoming: Path, filename: str, rules: Rules = Rules(), folder: Path | None = None,
              fmt: str = "mp3") -> Added:
    """Copy the download into the folder (named, caps), in its own format, not mastered (owner, 2026-12-22): it shows as
    to do. `becomes` set: mastering will also convert it, and it stays out of Serato until then (`queue`). A file on the
    re-download list added anyway isn't converted: it goes in as it is. Not put in a crate here."""
    source_suffix = Path(filename).suffix.lower()
    names = clean_names(*read_names(incoming, Path(nfc(filename)).stem))
    target, m = plan(incoming, filename, fmt, folder, rules.rename_added)
    dest = _with_suffix(target, source_suffix)
    v = classify(m, rules)
    becomes = target.suffix.lower().lstrip(".") if target != dest and not v.redownload else None
    for p in {dest, target} if becomes else {dest}:
        if p.exists():
            raise AddError(f"{p.name} is already in {p.parent.name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.stem}.masterz-tmp{dest.suffix}")  # its real extension last: mutagen goes by it
    try:
        shutil.copyfile(incoming, tmp)
        carry_info_tags(incoming, tmp)
        # Renaming on: name and tags in capitals. Off: the tags stay as the download has them.
        if rules.rename_added:
            caps_any(tmp, names)
            names = (names[0].upper(), names[1].upper())
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    with open(mastering.log_file(), "a") as f:
        f.write(json.dumps({"action": "add", "path": str(dest), "from": filename, "becomes": becomes,
                            "date": datetime.now().isoformat(timespec="seconds")}) + "\n")
    remember(dest, replace(m, path=str(dest)).to_dict())  # the same audio as the download, measured by the check
    if becomes:
        message = f"added, to master: it becomes {FORMAT_NAMES[becomes]}, then goes into Serato"
    elif v.redownload:
        message = f"added as it is: {m.quality}, on the re-download list"
    else:
        message = "added, to master" if v.touched else f"added, {m.lufs:.1f} LUFS: nothing to do"
    return Added(str(dest), *names, message, becomes)


# Converting: a track added in another format than the one aimed for (owner, 2026-12-22). Serato links cues, play count
# and crates to a file's path, extension included, so it's converted before Serato ever sees it, or never.

def converted_path(path: Path, becomes: str) -> Path:
    return _with_suffix(path, FORMATS[becomes])


def convert(path: Path, m: Measurement, rules: Rules, becomes: str) -> tuple[str, str, dict, str | None]:
    """The track in the format it `becomes`, mastered in the same go if it needs it; to MP3, one encode only.
    ("done", what was done, the new file's measurement, why it was left as is). The file it was made from goes to the
    backup folder (MP3: redo and undo start from it) or, for WAV and AIFF (same audio, nothing lost), to the Trash.
    It goes last: until then nothing is lost if this stops halfway."""
    dest = converted_path(path, becomes)
    if dest.exists():
        raise AddError(f"{dest.name} is already in {dest.parent.name}")
    names = read_names(path)
    tmp = dest.with_name(f".{dest.name}.masterz-tmp")
    left = None
    try:
        if becomes == "mp3":
            info, done, after = mastering.encode_once(path, m, rules, tmp)
            tmp.write_bytes(tag_from(path, tmp.with_name(tmp.name + ".tag")) + tmp.read_bytes())
        else:
            mastering.report("converting", 0.05)
            to_pcm(path, tmp, dest.suffix)
            info, done, after = None, "", None
        if rules.rename_added:
            caps(tmp, names=names)
        if info:
            tags.mark_mastered(tmp, info, 0.0)
        if becomes == "mp3":
            mastering.keep_original(dest, path)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    if becomes == "mp3":
        left = done.removeprefix("left as is: ") if done.startswith("left as is: ") else None
        after = replace(after, path=str(dest)) if after else measure(dest)
        path.unlink()  # a checked copy is in the backup folder
        result = after.to_dict()
    else:
        now = measure(dest)
        result, v = now.to_dict(), classify(now, rules)
        done = f"{now.lufs:.1f} LUFS: nothing to do"
        if v.touched and not v.redownload:
            outcome, value = mastering.master_one(dest, now, v, rules, serato_knows=False)
            if outcome == "done":
                result, done = value.after, f"mastered {value.lufs_before:.1f} → {value.lufs_after:.1f} LUFS"
            elif outcome == "left-alone":
                left, done = value, f"left as is: {value}"
            else:
                done = f"mastering failed: {value}"
        _to_trash(path)
    with open(mastering.log_file(), "a") as f:
        f.write(json.dumps({"action": "convert", "path": str(dest), "from": str(path), "mastered": info,
                            "date": datetime.now().isoformat(timespec="seconds")}) + "\n")
    return "done", f"now {FORMAT_NAMES[becomes]}, {done}", result, left


def convert_one(path: Path, m: Measurement, rules: Rules, becomes: str, progress=None) -> tuple[str, str, dict | None, str | None]:
    """`convert` for a process pool: never raises. ("failed", why, None, None) when nothing was changed."""
    try:
        with mastering.progress_into(progress, str(path)):
            return convert(path, m, rules, becomes)
    except Exception as e:
        return "failed", str(e), None, None


# The download, once it's in the library: to the Trash (owner, 2026-11-19)

IGNORED = {".DS_Store"}


def _to_trash(p: Path) -> Path:
    trash = Path.home() / ".Trash"
    target = trash / p.name
    if target.exists():
        target = trash / f"{p.stem} {datetime.now():%H%M%S%f}{p.suffix}"
    shutil.move(p, target)
    return target


def _within(p: Path, folder: Path | None) -> bool:
    return bool(folder) and p.is_relative_to(folder)


def find_download(filename: str, content: Path, source: Path | None = None) -> Path | None:
    """The picked file on disk, same bytes: `source` when the Mac's dialog gave its path, else found by name in
    Downloads (its subfolders too: an album unzipped there) or in Soulseek's downloads. Never anywhere else, so a
    file picked from the library itself is never taken (owner, 2026-12-14)."""
    name = Path(filename).name
    size = content.stat().st_size
    downloads, soulseek = folders.downloads(), folders.soulseek()
    if source is not None:
        candidates = [source] if _within(source, downloads) or _within(source, soulseek) else []
    else:
        candidates = [downloads / name] + (sorted(downloads.rglob(name)) if downloads.is_dir() else []) + (
            sorted(soulseek.rglob(name)) if soulseek and soulseek.is_dir() else [])
    for c in candidates:
        try:
            if c.is_file() and c.stat().st_size == size and mastering.sha256(c) == mastering.sha256(content):
                return c
        except OSError:
            continue
    return None


def trash_download(filename: str, content: Path, source: Path | None = None) -> list[str]:
    """Move the download to the Trash, the file only (owner, 2026-12-14: an album's folder in Downloads stays); from
    Soulseek, also its folders up to the user's one, once nothing else is in them (another track of the same user
    stays, with its folders). What went to the Trash."""
    found = find_download(filename, content, source)
    if not found:
        return []
    gone = []
    soulseek = folders.soulseek()
    try:
        _to_trash(found)
        gone.append(str(found))
        if soulseek and found.is_relative_to(soulseek):
            folder = found.parent
            while folder != soulseek and folder.is_relative_to(soulseek):
                if any(f.name not in IGNORED for f in folder.iterdir()):
                    break
                _to_trash(folder)
                gone.append(str(folder))
                folder = folder.parent
    except OSError:
        pass
    return gone


# Picking files: the Mac's own dialog, opened on Soulseek's downloads when Soulseek is on, else Downloads (owner, 2026-11-19); a browser can't choose
# where its file picker starts.

def last_pick_file() -> Path:
    return workdir.in_session("reports/last_pick.txt", LAST_PICK_FILE)


def pick_start() -> Path:
    """Where the dialog opens: the folder of the last file picked (owner, 2026-12-14), or the nearest one above it
    still there; the first time, Soulseek's downloads when Soulseek is on, else Downloads."""
    try:
        last = Path(last_pick_file().read_text().strip())
    except OSError:
        last = None
    while last and last != last.parent and not last.is_dir():
        last = last.parent
    if last and last.is_dir() and last != last.parent:
        return last
    soulseek = folders.soulseek()
    return soulseek if soulseek and soulseek.is_dir() else folders.downloads()


def pick_files(prompt: str) -> list[Path]:
    """The files chosen in a macOS "choose file" dialog; [] if cancelled. Their folder is where the next one opens."""
    start = pick_start()
    script = [
        "activate",
        f'set picked to choose file with prompt "{prompt.replace(chr(34), "")}" default location '
        f'(POSIX file "{start}") with multiple selections allowed',
        'set out to ""',
        "repeat with f in picked",
        "set out to out & POSIX path of f & linefeed",
        "end repeat",
        "return out",
    ]
    r = subprocess.run(["osascript", *[x for line in script for x in ("-e", line)]], capture_output=True, text=True)
    if r.returncode != 0:  # cancelled
        return []
    picked = [Path(line) for line in r.stdout.splitlines() if line.strip()]
    if picked:
        f = last_pick_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(str(picked[0].parent))
    return picked


# Serato's crates: one entry appended at the end, nothing else changed

def _tag(name: str, payload: bytes) -> bytes:
    return name.encode("ascii") + len(payload).to_bytes(4, "big") + payload


def append_to_crate(crate_name: str, path: Path, serato_dir: Path | None = None) -> bool:
    """Add `path` at the end of the crate. False if it was there already. Serato must be closed."""
    serato_dir = serato.current_dir(serato_dir)
    if serato_dir is None:
        raise AddError("No Serato library is connected")
    if mastering.serato_running():
        raise AddError("Serato is open: close it first")
    crate = next((c for c in serato.list_crates(serato_dir) if c.name == crate_name), None)
    if not crate:
        raise AddError(f"no crate named {crate_name}")
    before = serato.crate_tracks(crate, serato_dir)
    if path in before:
        return False
    data = crate.file.read_bytes()
    relative = nfc(str(path.relative_to(serato.drive_root(serato_dir))))
    new = data + _tag("otrk", _tag("ptrk", relative.encode("utf-16-be")))

    backup = crate_backup_dir() / f"{crate.file.stem} {datetime.now():%Y-%m-%d %H%M%S}.crate"
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(crate.file, backup)
    if backup.read_bytes() != data:
        raise AddError("crate backup differs from the crate")
    tmp = crate.file.with_name(f".{crate.file.name}.masterz-tmp")
    tmp.write_bytes(new)
    after = serato.crate_tracks(serato.Crate(crate.name, tmp), serato_dir)
    if after != before + [path]:
        tmp.unlink()
        raise AddError("the crate didn't read back as expected: not written")
    shutil.copymode(crate.file, tmp)
    os.replace(tmp, crate.file)
    with open(mastering.log_file(), "a") as f:
        f.write(json.dumps({"action": "crate-append", "crate": crate_name, "path": str(path), "backup": str(backup),
                            "date": datetime.now().isoformat(timespec="seconds")}) + "\n")
    return True


def load_pending() -> list[dict]:
    try:
        return json.loads(pending_file().read_text())
    except (OSError, ValueError):
        return []


def _save_pending(items: list[dict]) -> None:
    f = pending_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1, ensure_ascii=False))
    os.replace(tmp, f)


def queue(crate_name: str, path: Path, becomes: str | None = None) -> None:
    """`becomes`: a track still to be converted; it's held out of Serato until then, or until its format is kept."""
    with PENDING_LOCK:
        items = load_pending()
        if not any(i["crate"] == crate_name and i["path"] == str(path) for i in items):
            items.append({"crate": crate_name, "path": str(path), "date": datetime.now().isoformat(timespec="seconds")}
                         | ({"becomes": becomes} if becomes else {}))
        _save_pending(items)


def held() -> dict[Path, str]:
    """Tracks not in Serato yet because they're still to be converted, and the format each one becomes."""
    return {Path(i["path"]): i["becomes"] for i in load_pending() if i.get("becomes")}


def release(path: Path, new: Path | None = None) -> bool:
    """The track may go into Serato: converted (`new`: its file now), or kept in its own format. False if not held."""
    with PENDING_LOCK:
        items, found = load_pending(), False
        for i in items:
            if i["path"] == str(path) and i.pop("becomes", None):
                i["path"], found = str(new or path), True
        if found:
            _save_pending(items)
        return found


def apply_pending(serato_dir: Path | None = None) -> list[dict]:
    """Add the waiting tracks to their crates, if Serato is closed. The ones done (or failed, with why)."""
    with PENDING_LOCK:
        items = load_pending()
        if not items or mastering.serato_running() or serato.current_dir(serato_dir) is None:
            return []  # nothing waiting, Serato open, or no library connected (they wait)
        done, left = [], []
        for item in items:
            path = Path(item["path"])
            if item.get("becomes"):
                new = converted_path(path, item["becomes"])
                if path.exists() or not new.exists():  # still to convert: Serato mustn't see it yet
                    left.append(item)
                    continue
                path = new  # converted, but the app stopped before saying so
                item = {k: v for k, v in item.items() if k != "becomes"} | {"path": str(new)}
            if not path.exists():  # removed meanwhile: nothing to add
                done.append(item | {"ok": False, "message": "the file is gone"})
                continue
            try:
                append_to_crate(item["crate"], path, serato_dir)
                done.append(item | {"ok": True})
            except AddError as e:
                if mastering.serato_running():  # opened meanwhile: try again later
                    left.append(item)
                else:
                    done.append(item | {"ok": False, "message": str(e)})
        _save_pending(left)
        return done


def pending_under(prefix: str) -> list[Path]:
    """Tracks waiting for a crate or one of its subcrates."""
    return [Path(i["path"]) for i in load_pending()
            if i["crate"] == prefix or i["crate"].startswith(prefix + serato.CRATE_SEPARATOR)]
