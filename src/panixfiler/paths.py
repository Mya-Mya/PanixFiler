"""Mapping from URL paths to real paths inside the served root."""

import os
from pathlib import Path


class PathError(ValueError):
    """The requested path is invalid or leaves the served root."""


def split_parts(rel: str) -> list[str]:
    parts = [p for p in rel.split("/") if p]
    for part in parts:
        if part in (".", "..") or "\0" in part:
            raise PathError(
                f"Invalid path {rel!r}: '.' and '..' segments and NUL are not allowed."
            )
        # Backslash and colon are ordinary characters on Linux only.
        if os.name == "nt" and ("\\" in part or ":" in part):
            raise PathError(
                f"Invalid path {rel!r}: '\\' and ':' are not allowed on Windows."
            )
    return parts


def check_name(name: str) -> str:
    """Validate a single file or directory name."""
    if split_parts(name) != [name]:
        raise PathError(f"Invalid name {name!r}: must be a single path segment.")
    return name


def resolve(root: Path, rel: str) -> Path:
    """Return the real path for reading. Symlinks must not lead outside the root."""
    path = root.joinpath(*split_parts(rel)).resolve()
    if not path.is_relative_to(root):
        raise PathError(f"Path {rel!r} resolves outside the served root.")
    return path


def resolve_entry(root: Path, rel: str) -> Path:
    """Return the directory entry itself, so that a symlink is not followed.

    Used for rename, move, copy and delete. The root itself is rejected.
    """
    parts = split_parts(rel)
    if not parts:
        raise PathError("The root directory cannot be modified.")
    parent = resolve(root, "/".join(parts[:-1]))
    return parent / parts[-1]


def relative(root: Path, path: Path) -> str:
    """Return the URL form of a path under the root ('' for the root)."""
    rel = path.relative_to(root).as_posix()
    return "" if rel == "." else rel
