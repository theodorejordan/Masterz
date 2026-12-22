"""The two tag changes Masterz makes on a mastered file; every other tag frame is kept byte for byte.

- `TXXX:MASTERZ`: what was done (so the crate browser knows the track is mastered, and Rekordbox carries it along).
- Serato's auto-gain (`GEOB:Serato Autotags`, text "bpm\\0autogain\\0gaindb\\0"): lowered by the loudness Masterz
  added, so Serato's Auto Gain keeps playing the track at the right level without re-analysing it.
  `gaindb` (the owner's manual gain in Serato) is not changed.

The ID3 tag is edited here at the byte level, not with a tag library: re-saving with one rewrites other frames
(found on a real file: a comment with an invalid language code came back changed). ID3 lives at the start of an MP3,
and in a chunk of a WAV ("id3 ") or AIFF ("ID3 ") file: players look for that exact spelling.
"""

import json
from dataclasses import dataclass
from pathlib import Path

MASTERZ_KEY = "MASTERZ"
AUTOTAGS = "Serato Autotags"


class TagError(Exception):
    pass


def syncsafe(b: bytes) -> int:
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def to_syncsafe(n: int) -> bytes:
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def _text_field(b: bytes, encoding: int) -> tuple[str, bytes]:
    """(text up to its terminator, what follows)."""
    if encoding in (1, 2):  # UTF-16: two-byte terminator on an even position
        for i in range(0, len(b) - 1, 2):
            if b[i : i + 2] == b"\x00\x00":
                return b[:i].decode("utf-16" if encoding == 1 else "utf-16-be", "replace"), b[i + 2 :]
        raise TagError("unterminated UTF-16 text")
    end = b.index(b"\x00")
    return b[:end].decode("latin-1" if encoding == 0 else "utf-8", "replace"), b[end + 1 :]


def _geob_parts(data: bytes) -> tuple[str, bytes]:
    """(description, object) of a GEOB frame: encoding, mime type, filename, description, object."""
    enc, rest = data[0], data[1:]
    rest = rest[rest.index(b"\x00") + 1 :]  # mime type, always latin-1
    _, rest = _text_field(rest, enc)  # filename
    return _text_field(rest, enc)


@dataclass
class Frame:
    fid: str
    flags: bytes
    data: bytes

    @property
    def key(self) -> str:
        """"GEOB:Serato Autotags", "TXXX:SERATO_PLAYCOUNT", or just the frame id for other frames."""
        try:
            if self.fid == "TXXX":
                return f"TXXX:{_text_field(self.data[1:], self.data[0])[0]}"
            if self.fid == "GEOB":
                return f"GEOB:{_geob_parts(self.data)[0]}"
        except (TagError, ValueError, IndexError):
            pass
        return self.fid


@dataclass
class Tag:
    version: int  # 3 or 4
    frames: list[Frame]
    size: int  # size of the tag body (frames + padding), from the header

    @classmethod
    def parse(cls, tag: bytes) -> "Tag":
        if tag[:3] != b"ID3" or tag[3] not in (3, 4):
            raise TagError(f"ID3v2.{tag[3] if len(tag) > 3 else '?'} not handled")
        if tag[5] & 0xC0:  # unsynchronisation or extended header: rare, not handled
            raise TagError("ID3 tag with unsynchronisation or extended header")
        size = syncsafe(tag[6:10])
        body = tag[10 : 10 + size]
        frames = []
        i = 0
        while i + 10 <= len(body) and body[i] != 0:
            fid = body[i : i + 4].decode("latin-1")
            fsize = syncsafe(body[i + 4 : i + 8]) if tag[3] == 4 else int.from_bytes(body[i + 4 : i + 8], "big")
            frames.append(Frame(fid, body[i + 8 : i + 10], body[i + 10 : i + 10 + fsize]))
            i += 10 + fsize
        return cls(tag[3], frames, size)

    def render(self) -> bytes:
        """The tag as bytes, keeping its original size when the frames still fit (the audio doesn't move)."""
        body = b"".join(
            f.fid.encode("latin-1")
            + (to_syncsafe(len(f.data)) if self.version == 4 else len(f.data).to_bytes(4, "big"))
            + f.flags + f.data
            for f in self.frames
        )
        size = self.size if len(body) <= self.size else len(body) + 1024
        return b"ID3" + bytes([self.version, 0, 0]) + to_syncsafe(size) + body + b"\x00" * (size - len(body))

    def get(self, key: str) -> Frame | None:
        return next((f for f in self.frames if f.key == key), None)


# Where the tag is in each kind of file

def _id3_size(data: bytes) -> int:
    return 10 + syncsafe(data[6:10]) + (10 if data[5] & 0x10 else 0) if data[:3] == b"ID3" else 0


def _find_chunk(data: bytes) -> tuple[int, int] | None:
    """(start of the chunk header, size) of the ID3 chunk of a WAV or AIFF file."""
    order = "big" if data[:4] == b"FORM" else "little"
    i = 12
    while i + 8 <= len(data):
        cid, size = data[i : i + 4], int.from_bytes(data[i + 4 : i + 8], order)
        if cid in (b"id3 ", b"ID3 "):
            return i, size
        i += 8 + size + (size & 1)
    return None


def read_tag(data: bytes) -> Tag | None:
    if data[:4] in (b"RIFF", b"FORM"):
        found = _find_chunk(data)
        return Tag.parse(data[found[0] + 8 : found[0] + 8 + found[1]]) if found else None
    return Tag.parse(data) if data[:3] == b"ID3" else None


def read_tag_file(path: Path) -> Tag | None:
    """`read_tag` on a file, reading only the tag: the audio is skipped with seeks. Reading whole files made opening a
    crate on the demo's cold disk take 19 s for 13 tracks (2026-12-10)."""
    with path.open("rb") as f:
        head = f.read(10)
        if head[:4] in (b"RIFF", b"FORM"):  # walk the chunk headers, as _find_chunk does
            order = "big" if head[:4] == b"FORM" else "little"
            end = f.seek(0, 2)
            i = 12
            while i + 8 <= end:
                f.seek(i)
                header = f.read(8)
                cid, size = header[:4], int.from_bytes(header[4:8], order)
                if cid in (b"id3 ", b"ID3 "):
                    return Tag.parse(f.read(size))
                i += 8 + size + (size & 1)
            return None
        if head[:3] != b"ID3":
            return None
        return Tag.parse(head + f.read(syncsafe(head[6:10])))  # a cut-off header fails as in read_tag


def write_tag(data: bytes, tag: Tag) -> bytes:
    new = tag.render()
    if data[:4] not in (b"RIFF", b"FORM"):
        return new + data[_id3_size(data) :]
    order = "big" if data[:4] == b"FORM" else "little"
    found = _find_chunk(data)
    # An AIFF's chunk is "ID3 ", in capitals: Masterz wrote "id3 " until 2026-12-22, which no other program read
    cid = b"ID3 " if order == "big" else b"id3 "
    if found:
        start, size = found
        if order == "little":
            cid = data[start : start + 4]
        end = start + 8 + size + (size & 1)
    else:
        start = end = len(data)
    chunk = cid + len(new).to_bytes(4, order) + new + (b"\x00" if len(new) & 1 else b"")
    out = data[:start] + chunk + data[end:]
    return out[:4] + (len(out) - 8).to_bytes(4, order) + out[8:]


# The two changes

def shift_autogain(data: bytes, loudness_added_db: float) -> bytes:
    """`data`: the whole GEOB frame. Only the autogain number in its object changes."""
    obj = _geob_parts(data)[1]
    head = data[: len(data) - len(obj)]
    fields = obj[2:].split(b"\x00")
    autogain = float(fields[1])
    return head + obj[:2] + b"\x00".join([fields[0], f"{autogain - loudness_added_db:.3f}".encode(), *fields[2:]])


def masterz_frame(info: dict) -> Frame:
    text = json.dumps(info)  # ASCII only, so latin-1 (encoding 0) is valid in ID3v2.3 and v2.4
    return Frame("TXXX", b"\x00\x00", b"\x00" + MASTERZ_KEY.encode() + b"\x00" + text.encode("latin-1"))


def rewrite_tag(path: Path, loudness_added_db: float, info: dict | None) -> None:
    """Serato's auto-gain shifted by the loudness added; the Masterz mark set to `info`, or removed when None
    (a replaced track's new audio isn't mastered)."""
    data = path.read_bytes()
    tag = read_tag(data) or Tag(4, [], 0)
    frames = []
    for f in tag.frames:
        if f.key == f"TXXX:{MASTERZ_KEY}":
            continue
        if f.key == f"GEOB:{AUTOTAGS}" and f.flags == b"\x00\x00":
            f = Frame(f.fid, f.flags, shift_autogain(f.data, loudness_added_db))
        frames.append(f)
    if info is not None:
        frames.append(masterz_frame(info))
    path.write_bytes(write_tag(data, Tag(tag.version, frames, tag.size)))


def mark_mastered(path: Path, info: dict, loudness_added_db: float) -> None:
    rewrite_tag(path, loudness_added_db, info)


def read_masterz(path: Path) -> dict | None:
    try:
        tag = read_tag_file(path)
        frame = tag.get(f"TXXX:{MASTERZ_KEY}") if tag else None
        return json.loads(frame.data[1:].split(b"\x00", 1)[1].decode("latin-1")) if frame else None
    except (TagError, OSError, ValueError, IndexError):
        return None


def frames_snapshot(path: Path) -> dict[str, tuple[bytes, bytes]]:
    """Every tag frame (flags, bytes) by key, Masterz's own left out: to check nothing changed by mistake."""
    tag = read_tag(path.read_bytes())
    snap: dict[str, tuple[bytes, bytes]] = {}
    for i, f in enumerate(tag.frames if tag else []):
        if f.key != f"TXXX:{MASTERZ_KEY}":
            snap[f"{f.key}#{i}" if f.key in snap else f.key] = (f.flags, f.data)
    return snap
