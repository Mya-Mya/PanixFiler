"""Pages and file delivery (GET)."""

from flask import (
    Blueprint,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from PIL import Image

from . import fsops
from .paths import PathError, relative, resolve

bp = Blueprint("views", __name__)


def locate(rel: str):
    try:
        path = resolve(current_app.config["ROOT"], rel)
    except (PathError, OSError):
        abort(404)
    if not path.exists():
        abort(404)
    return path


def sort_args() -> dict[str, str]:
    sort = request.args.get("sort")
    order = request.args.get("order")
    return {
        "sort": sort if sort in ("name", "mtime") else "name",
        "order": order if order in ("asc", "desc") else "asc",
    }


def crumbs(rel: str) -> list[tuple[str, str]]:
    parts = [p for p in rel.split("/") if p]
    return [(name, "/".join(parts[: i + 1])) for i, name in enumerate(parts)]


def child_of(rel: str, name: str) -> str:
    return f"{rel}/{name}" if rel else name


@bp.get("/")
def index():
    return redirect(url_for("views.listing"))


@bp.get("/l/", defaults={"rel": ""})
@bp.get("/l/<path:rel>")
def listing(rel: str):
    rel = rel.strip("/")
    path = locate(rel)
    if not path.is_dir():
        return redirect(url_for("views.view", rel=rel))
    args = sort_args()
    return render_template(
        "list.html",
        rel=rel,
        crumbs=crumbs(rel),
        entries=fsops.list_directory(path, **args),
        child_of=child_of,
        **args,
    )


@bp.get("/v/<path:rel>")
def view(rel: str):
    rel = rel.strip("/")
    path = locate(rel)
    if path.is_dir():
        return redirect(url_for("views.listing", rel=rel))
    parent_rel = rel.rpartition("/")[0]
    name = rel.rpartition("/")[2]
    args = sort_args()
    context = {
        "rel": rel,
        "name": name,
        "parent_rel": parent_rel,
        "crumbs": crumbs(parent_rel),
        **args,
    }
    kind = fsops.kind_of(name)

    if kind == "image":
        parent = locate(parent_rel)
        names = [
            e.name for e in fsops.list_directory(parent, **args) if e.kind == "image"
        ]
        i = names.index(name) if name in names else -1
        prev_name = names[i - 1] if i > 0 else None
        next_name = names[i + 1] if 0 <= i < len(names) - 1 else None
        return render_template(
            "image.html",
            prev_rel=prev_name and child_of(parent_rel, prev_name),
            next_rel=next_name and child_of(parent_rel, next_name),
            **context,
        )
    if kind == "video":
        return render_template("video.html", **context)
    if kind in ("text", "markdown", "other"):
        # Files with an unknown extension are edited if they look like text.
        loaded = fsops.read_text(path)
        if loaded is not None:
            text, encoding, newline = loaded
            return render_template(
                "edit.html",
                text=text,
                encoding=encoding,
                newline="crlf" if newline == "\r\n" else "lf",
                mtime=str(path.stat().st_mtime_ns),
                **context,
            )
    return redirect(url_for("views.raw", rel=rel))


@bp.get("/raw/<path:rel>")
def raw(rel: str):
    path = locate(rel)
    if not path.is_file():
        abort(404)
    name = rel.rstrip("/").rpartition("/")[2]
    mimetype = fsops.mimetype_of(name)
    is_media = mimetype.startswith(("image/", "video/", "audio/"))
    inline = is_media or mimetype == "application/pdf"
    response = send_file(
        path,
        mimetype=mimetype,
        as_attachment=not inline or "download" in request.args,
        download_name=name,
        conditional=True,
    )
    # Never run scripts of served files (e.g. SVG) in the origin of this app.
    # PDF is excluded because the browser's PDF viewer does not work in a sandbox.
    if mimetype != "application/pdf":
        response.headers["Content-Security-Policy"] = "sandbox"
    return response


@bp.get("/thumb/<path:rel>")
def thumb(rel: str):
    path = locate(rel)
    if not path.is_file() or fsops.kind_of(path.name) != "image":
        abort(404)
    if path.suffix.lower() == ".svg":
        return redirect(
            url_for("views.raw", rel=relative(current_app.config["ROOT"], path))
        )
    try:
        cached = fsops.thumbnail(path, current_app.config["CACHE_DIR"])
    except (OSError, ValueError, Image.DecompressionBombError):
        abort(404)
    return send_file(cached, mimetype="image/webp", conditional=True)
