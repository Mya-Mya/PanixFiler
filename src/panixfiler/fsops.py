"""File system operations."""

import hashlib
import mimetypes
import os
import shutil
import stat
import tempfile
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path

from PIL import Image, ImageOps
from send2trash import send2trash

from .paths import PathError

MAX_EDIT_BYTES = 5 * 1024 * 1024
THUMB_SIZE = (96, 96)
TEMP_PREFIX = ".panixfiler-"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".avif"}
VIDEO_EXTS = {".mp4", ".webm", ".ogv", ".mov", ".m4v", ".mkv"}
AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac"}
ARCHIVE_EXTS = {".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar", ".zst"}
MARKDOWN_EXTS = {".md", ".markdown"}
TEXT_EXTS = set(
    ".txt .log .csv .tsv .json .jsonl .yaml .yml .toml .ini .cfg .conf .env .xml "
    ".html .htm .css .js .mjs .ts .tsx .jsx .py .sh .bat .ps1 .c .h .cpp .hpp .cs "
    ".java .kt .go .rs .rb .php .lua .r .sql .tex .bib".split()
)
ICONS = {
    "directory": "📁",
    "image": "🖼️",
    "video": "🎬",
    "audio": "🎵",
    "archive": "🗜️",
    "markdown": "📝",
    "text": "📄",
    "pdf": "📕",
    "other": "📦",
}


def kind_of(name: str) -> str:
    ext = Path(name).suffix.lower()
    for kind, exts in (
        ("image", IMAGE_EXTS),
        ("video", VIDEO_EXTS),
        ("audio", AUDIO_EXTS),
        ("archive", ARCHIVE_EXTS),
        ("markdown", MARKDOWN_EXTS),
        ("text", TEXT_EXTS),
        ("pdf", {".pdf"}),
    ):
        if ext in exts:
            return kind
    return "other"


def mimetype_of(name: str) -> str:
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


@dataclass
class Entry:
    name: str
    kind: str
    size: int
    mtime: float

    @property
    def icon(self) -> str:
        return ICONS[self.kind]

    @property
    def size_text(self) -> str:
        if self.kind == "directory":
            return ""
        size = float(self.size)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    @property
    def mtime_text(self) -> str:
        return datetime.fromtimestamp(self.mtime).strftime("%Y-%m-%d %H:%M")


def list_directory(path: Path, sort: str = "name", order: str = "asc") -> list[Entry]:
    """List a directory with sub-directories first."""
    entries = []
    for child in path.iterdir():
        try:
            child.name.encode("utf-8")  # Names that are not UTF-8 cannot be shown.
            try:
                info = child.stat()
            except OSError:  # Broken symlink
                info = child.lstat()
        except (OSError, UnicodeEncodeError):
            continue
        is_dir = stat.S_ISDIR(info.st_mode)
        kind = "directory" if is_dir else kind_of(child.name)
        entries.append(Entry(child.name, kind, info.st_size, info.st_mtime))

    def key(entry: Entry):
        if sort == "mtime":
            return (entry.mtime, entry.name.casefold())
        return (entry.name.casefold(), entry.name)

    entries.sort(key=key, reverse=order == "desc")
    entries.sort(key=lambda e: e.kind != "directory")
    return entries


def read_text(path: Path) -> tuple[str, str, str] | None:
    """Return (text, encoding, newline), or None if it is not an editable text."""
    if path.stat().st_size > MAX_EDIT_BYTES:
        return None
    data = path.read_bytes()
    if b"\0" in data:
        return None
    encodings = (
        ["utf-8-sig"] if data.startswith(b"\xef\xbb\xbf") else ["utf-8", "cp932"]
    )
    for encoding in encodings:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        newline = "\r\n" if "\r\n" in text else "\n"
        return text.replace("\r\n", "\n"), encoding, newline
    return None


@contextmanager
def atomic_target(path: Path):
    """Yield a temporary path that replaces `path` only if the block succeeds."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=TEMP_PREFIX, suffix=".tmp")
    os.close(fd)
    temp = Path(name)
    try:
        yield temp
        if path.exists():
            shutil.copymode(path, temp)
        else:
            # mkstemp creates private files. Apply the usual permissions instead.
            mask = os.umask(0)
            os.umask(mask)
            temp.chmod(0o666 & ~mask)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def write_text(path: Path, text: str, encoding: str, newline: str) -> None:
    data = text.replace("\r\n", "\n").replace("\n", newline).encode(encoding)
    with atomic_target(path) as temp:
        temp.write_bytes(data)


def thumbnail(path: Path, cache_dir: Path) -> Path:
    """Return the cached thumbnail of an image, creating it if needed."""
    info = path.stat()
    key = f"{path}\0{info.st_mtime_ns}\0{info.st_size}"
    target = (
        cache_dir / "thumbs" / f"{hashlib.sha256(os.fsencode(key)).hexdigest()}.webp"
    )
    if target.is_file():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(path) as image:
        image.draft("RGB", THUMB_SIZE)
        small = ImageOps.exif_transpose(image)
        small.thumbnail(THUMB_SIZE)
        if small.mode not in ("RGB", "RGBA"):
            small = small.convert("RGBA")
        with atomic_target(target) as temp:
            small.save(temp, "WEBP")
    return target


def _check_destination(source: Path, dest_dir: Path) -> Path:
    if not os.path.lexists(source):
        raise PathError(f"Source {source} not found.")
    target = dest_dir / source.name
    if os.path.lexists(target):
        raise PathError(f"{source.name!r} already exists in {dest_dir}.")
    is_real_dir = source.is_dir() and not source.is_symlink()
    if is_real_dir and dest_dir.is_relative_to(source.resolve()):
        raise PathError(f"Cannot move or copy {source} into itself.")
    return target


def move(source: Path, dest_dir: Path) -> None:
    shutil.move(source, _check_destination(source, dest_dir))


def copy(source: Path, dest_dir: Path) -> None:
    target = _check_destination(source, dest_dir)
    if source.is_dir() and not source.is_symlink():
        shutil.copytree(source, target, symlinks=True)
    else:
        shutil.copy2(source, target, follow_symlinks=False)


def rename(source: Path, name: str) -> None:
    if not os.path.lexists(source):
        raise PathError(f"Source {source} not found.")
    target = source.with_name(name)
    # samefile allows a change of letter case on case-insensitive file systems.
    if os.path.lexists(target) and not (target.exists() and source.samefile(target)):
        raise PathError(f"{name!r} already exists in {source.parent}.")
    source.rename(target)


def trash(path: Path) -> None:
    if not os.path.lexists(path):
        raise PathError(f"Target {path} not found.")
    send2trash(path)


def save_upload(
    target: Path, save: Callable[[Path], None], mode: str, size: int
) -> str:
    """Store an uploaded file according to the conflict mode.

    mode: '' (no conflict expected), 'overwrite', 'size' or 'skip'.
    Returns 'saved' or 'skipped'.
    """
    if os.path.lexists(target):
        if target.is_dir():
            raise PathError(
                f"A folder named {target.name!r} already exists in {target.parent}."
            )
        if mode == "skip":
            return "skipped"
        if mode == "size" and target.exists() and target.stat().st_size == size:
            return "skipped"
        if mode not in ("overwrite", "size"):
            raise PathError(
                f"A file named {target.name!r} already exists in {target.parent}."
            )
    with atomic_target(target) as temp:
        save(temp)
    return "saved"


def load_patterns(path: Path) -> list[str]:
    """Read one name or glob pattern per line. '#' starts a comment line."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return [s for s in (line.strip() for line in lines) if s and not s.startswith("#")]


def read_confirm_patterns(path: Path | None) -> list[str]:
    """Reload the confirm list so that edits apply without restarting the server.

    A missing or unreadable file means no patterns.
    """
    if path is None:
        return []
    try:
        return load_patterns(path)
    except OSError:
        return []


def match_patterns(parts: list[str], patterns: list[str]) -> str | None:
    """Return the first path component that matches any pattern."""
    for part in parts:
        if any(part == p or fnmatch(part, p) for p in patterns):
            return part
    return None
