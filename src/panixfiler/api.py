"""JSON endpoints."""

import shutil

from flask import Blueprint, abort, current_app, jsonify, request

from . import fsops
from .paths import PathError, check_name, resolve, resolve_entry, split_parts

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.errorhandler(PathError)
def path_error(error: PathError):
    return jsonify(error=str(error)), 400


def root():
    return current_app.config["ROOT"]


def body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Request body must be a JSON object.")
    return data


def field(data: dict, key: str, type_: type = str):
    value = data.get(key)
    if not isinstance(value, type_):
        abort(400, f"Invalid field {key!r}: expected {type_.__name__}.")
    return value


def directory(rel: str):
    path = resolve(root(), rel)
    if not path.is_dir():
        raise PathError(f"Directory {rel or '/'} not found.")
    return path


def for_each(items: list, operation):
    """Apply an operation to every item and report each result."""
    results = []
    for item in items:
        try:
            operation(resolve_entry(root(), str(item)))
            results.append({"path": item, "ok": True})
        except (PathError, OSError, shutil.Error) as error:
            results.append({"path": item, "ok": False, "error": str(error)})
    return jsonify(results=results)


@bp.get("/dirs")
def dirs():
    path = directory(request.args.get("path", ""))
    names = [e.name for e in fsops.list_directory(path) if e.kind == "directory"]
    return jsonify(dirs=names)


@bp.post("/save")
def save():
    data = body()
    rel = field(data, "path")
    path = resolve(root(), rel)
    encoding = field(data, "encoding")
    if encoding not in ("utf-8", "utf-8-sig", "cp932"):
        abort(400, f"Invalid encoding {encoding!r}: use utf-8, utf-8-sig or cp932.")
    if not path.is_file():
        raise PathError(f"File {rel} not found.")
    if not data.get("force") and str(path.stat().st_mtime_ns) != field(data, "mtime"):
        return (
            jsonify(error=f"File {rel} was modified after it was opened."),
            409,
        )
    newline = "\r\n" if data.get("newline") == "crlf" else "\n"
    try:
        fsops.write_text(path, field(data, "text"), encoding, newline)
    except UnicodeEncodeError:
        abort(400, f"Text contains characters that cannot be encoded as {encoding}.")
    return jsonify(mtime=str(path.stat().st_mtime_ns))


@bp.post("/upload/check")
def upload_check():
    data = body()
    dest = directory(field(data, "dir"))
    patterns = fsops.read_confirm_patterns(current_app.config["CONFIRM_LIST"])
    conflicts, confirm = [], []
    for item in field(data, "files", list):
        if not isinstance(item, dict):
            abort(
                400,
                "Invalid item in 'files': expected an object with 'path' and 'size'.",
            )
        rel = field(item, "path")
        parts = split_parts(rel)
        matched = fsops.match_patterns(parts, patterns)
        if matched is not None:
            confirm.append({"path": rel, "name": matched})
        target = dest.joinpath(*parts)
        if target.is_file():
            same_size = target.stat().st_size == item.get("size")
            conflicts.append({"path": rel, "same_size": same_size})
    return jsonify(conflicts=conflicts, confirm=confirm)


@bp.post("/upload")
def upload():
    dest = directory(request.form.get("dir", ""))
    parts = split_parts(request.form.get("path", ""))
    file = request.files.get("file")
    if not parts or file is None:
        abort(400, "Upload requires a 'file' part and a non-empty 'path' field.")
    # Resolve at every level so that a symlink cannot lead outside the root.
    base = dest
    for part in parts[:-1]:
        base = resolve(root(), (base / part).relative_to(root()).as_posix())
        base.mkdir(exist_ok=True)
    target = base / check_name(parts[-1])
    if target.is_symlink() and not target.resolve().is_relative_to(root()):
        raise PathError(f"Symlink {parts[-1]!r} points outside the served root.")
    size = file.stream.seek(0, 2)
    file.stream.seek(0)
    status = fsops.save_upload(target, file.save, request.form.get("mode", ""), size)
    return jsonify(status=status)


@bp.post("/move")
def move():
    data = body()
    dest = directory(field(data, "dest"))
    return for_each(field(data, "items", list), lambda p: fsops.move(p, dest))


@bp.post("/copy")
def copy():
    data = body()
    dest = directory(field(data, "dest"))
    return for_each(field(data, "items", list), lambda p: fsops.copy(p, dest))


@bp.post("/rename")
def rename():
    data = body()
    source = resolve_entry(root(), field(data, "path"))
    fsops.rename(source, check_name(field(data, "name")))
    return jsonify(ok=True)


@bp.post("/delete")
def delete():
    return for_each(field(body(), "items", list), fsops.trash)
