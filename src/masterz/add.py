"""Add a downloaded track to a crate (owner, 2026-11-19): pick the file in the app, Masterz does the rest.

1. `check`: what the file is (quality, re-download flags, already in the library?). Reads only, so the owner hears
   right away that a copy is bad and downloads another one.
2. `add_track`: the file goes to the add folder (settings) as "Artist - Title" (from its tags), title and artist in capitals
   (the owner's Serato convention), in the format chosen in the app (MP3 320k by default; lossy downloads always MP3),
   then mastered. A non-MP3 download becomes MP3 in one encode, its mastering applied before. The download left in
   ~/Downloads goes to the Trash.
3. The crate: `append_to_crate` adds one entry at the end of Serato's `.crate` file, after a backup of it, and only
   while Serato is closed (it rewrites crates when it quits). With Serato open, the track waits in
   `reports/pending_crates.json` and `apply_pending` adds it as soon as Serato is closed.
   Nothing in a crate is ever changed or removed, and Serato's database is never touched.

Mastering a new file with Serato open is safe: Serato doesn't know the file yet, so it never rewrites its tag.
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
from masterz.classify import TURN_DOWN, Rules, classify, recipe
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

FORMATS = {"mp3": ".mp3", "aiff": ".aiff", "wav": ".wav"}  # the owner's choice in the app, remembered there
LOSSLESS = ("flac", "alac")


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
                    "-disposition:v", "attached_pic", "-t", "0.05", "-c:a", "libmp3lame", "-map_metadata", "0",
                    "-id3v2_version", "3", "-write_xing", "0", "-f", "mp3", str(work)], check=True, capture_output=True)
    try:
        data = work.read_bytes()
        return data[: audio_io.id3v2_size(data)]
    finally:
        work.unlink(missing_ok=True)


def mp3_sample_rate(rate: int) -> int:
    return rate if rate in (44100, 48000) else 44100 if rate % 44100 == 0 else 48000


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
    converted: bool = False  # written in another format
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
    if dest.exists():
        return AddCheck(False, f"{dest.name} is already in {dest.parent.name}", dest.name)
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


def _master_message(outcome: str, value, dest: Path, rules: Rules) -> str:
    if outcome == "done":
        remember(dest, value.after)
        return f"mastered {value.lufs_before:.1f} → {value.lufs_after:.1f} LUFS"
    if outcome == "left-alone":
        mastering.record_left_alone(dest, value, rules)
        return f"left as is: {value}"
    return f"mastering failed: {value}"


def encode_once(source: Path, m: Measurement, rules: Rules, tmp: Path) -> tuple[dict | None, str, Measurement | None]:
    """A non-MP3 download written as MP3 320k with its mastering applied first: one encode only (owner, 2026-11-19).
    (Masterz mark or None, what was done, the MP3's measurement when it was made). `tmp` gets the MP3, without tags."""
    v = classify(m, rules)
    rate = mp3_sample_rate(m.sample_rate)
    audio, _ = audio_io.decode(source, rate)
    work = tmp.with_name(tmp.name + ".lame")
    if v.redownload or not v.touched:
        tmp.write_bytes(audio_io.encode_mp3(audio, rate, True, work))
        return None, "on the re-download list, not mastered" if v.redownload else f"{m.lufs:.1f} LUFS: nothing to do", None
    if v.verdict == TURN_DOWN:
        gain, reduction = v.gain_db, 0.0
        tmp.write_bytes(audio_io.encode_mp3(audio * 10 ** (gain / 20), rate, True, work))
        after = measure(tmp)
    else:
        ceiling = mastering.LIMITER_CEILING_DB
        for _ in range(mastering.MAX_TRIES):
            try:
                out, gain, reduction = mastering.bring_up_audio(audio, rate, v.gain_db, rules, ceiling)
            except mastering.LeftAlone as e:
                tmp.write_bytes(audio_io.encode_mp3(audio, rate, True, work))
                return None, f"left as is: {e}", None
            tmp.write_bytes(audio_io.encode_mp3(out, rate, True, work))
            after = measure(tmp)
            if after.true_peak <= rules.ceiling_dbtp:
                break
            ceiling -= after.true_peak - rules.ceiling_dbtp + mastering.CEILING_STEP_DB
        else:
            raise AddError(f"true peak {after.true_peak} dBTP stays above {rules.ceiling_dbtp}")
    info = {"v": mastering.VERSION, "mode": v.verdict, "gain": round(gain, 2), "limit": round(reduction, 2),
            "lufs_before": m.lufs, "lufs_after": after.lufs, "date": datetime.now().isoformat(timespec="seconds"),
            "from": m.quality, **recipe(v.verdict, m.plr < rules.dense_plr, rules)}  # the recipe: see classify.is_stale
    return info, f"mastered {m.lufs:.1f} → {after.lufs:.1f} LUFS", after


def to_pcm(source: Path, m: Measurement, tmp: Path, suffix: str) -> None:
    """A lossless download as WAV or AIFF (16-bit stays 16, the rest 24-bit), its tags in the file's ID3 chunk."""
    bits = "16" if m.codec.endswith("16le") or m.codec.endswith("16be") else "24"
    codec = f"pcm_s{bits}{'be' if suffix in ('.aif', '.aiff') else 'le'}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-map", "0:a:0", "-c:a", codec, "-map_metadata",
                    "-1", "-f", "aiff" if suffix in (".aif", ".aiff") else "wav", str(tmp)], check=True, capture_output=True)
    tag = tags.Tag.parse(tag_from(source, tmp.with_name(tmp.name + ".tag")))
    tmp.write_bytes(tags.write_tag(tmp.read_bytes(), tag))


def add_track(incoming: Path, filename: str, rules: Rules = Rules(), folder: Path | None = None,
              fmt: str = "mp3") -> Added:
    """Write the download into the folder (named, caps, in the format chosen) and master it. Not put in a crate here."""
    names = clean_names(*read_names(incoming, Path(nfc(filename)).stem))
    dest, m = plan(incoming, filename, fmt, folder, rules.rename_added)
    if dest.exists():
        raise AddError(f"{dest.name} is already in {dest.parent.name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    source_suffix = Path(filename).suffix.lower()

    tmp = dest.with_name(f".{dest.name}.masterz-tmp")
    info, done, after = None, None, None
    try:
        if dest.suffix.lower() == source_suffix:
            shutil.copyfile(incoming, tmp)  # mastered in place below, like any track
        elif dest.suffix == ".mp3":
            info, done, after = encode_once(incoming, m, rules, tmp)
            tag = tag_from(incoming, tmp.with_name(tmp.name + ".tag"))
            tmp.write_bytes(tag + tmp.read_bytes())
        else:
            to_pcm(incoming, m, tmp, dest.suffix)
        # Renaming on: name and tags in capitals. Off: the tags stay as the download has them.
        artist, title = caps(tmp, names=names) if rules.rename_added else names
        if info:
            tags.mark_mastered(tmp, info, 0.0)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    with open(mastering.log_file(), "a") as f:
        f.write(json.dumps({"action": "add", "path": str(dest), "from": filename, "mastered": info,
                            "date": datetime.now().isoformat(timespec="seconds")}) + "\n")

    # Measured again only when the audio isn't one already measured: tags don't change a measurement
    if done:  # converted to MP3 and mastered in the same pass
        remember(dest, (replace(after, path=str(dest)) if after else measure(dest)).to_dict())
        return Added(str(dest), artist, title, f"added as MP3 320k, {done}")
    m = replace(m, path=str(dest)) if dest.suffix.lower() == source_suffix else measure(dest)  # copied as it is: same audio
    remember(dest, m.to_dict())
    v = classify(m, rules)
    if v.redownload:
        return Added(str(dest), artist, title, f"added, not mastered: {m.quality}, on the re-download list")
    if not v.touched:
        return Added(str(dest), artist, title, f"added, {m.lufs:.1f} LUFS: nothing to do")
    outcome, value = mastering.master_one(dest, m, v, rules, serato_knows=False)
    return Added(str(dest), artist, title, f"added, {_master_message(outcome, value, dest, rules)}")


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


def queue(crate_name: str, path: Path) -> None:
    with PENDING_LOCK:
        items = load_pending()
        if not any(i["crate"] == crate_name and i["path"] == str(path) for i in items):
            items.append({"crate": crate_name, "path": str(path), "date": datetime.now().isoformat(timespec="seconds")})
        _save_pending(items)


def apply_pending(serato_dir: Path | None = None) -> list[dict]:
    """Add the waiting tracks to their crates, if Serato is closed. The ones done (or failed, with why)."""
    with PENDING_LOCK:
        items = load_pending()
        if not items or mastering.serato_running() or serato.current_dir(serato_dir) is None:
            return []  # nothing waiting, Serato open, or no library connected (they wait)
        done, left = [], []
        for item in items:
            path = Path(item["path"])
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
