"""Application factory and request-level protections."""

import ipaddress
import secrets
import socket
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request
from werkzeug.exceptions import HTTPException

from . import api, views

PAGE_CSP = (
    "default-src 'self'; "
    "style-src 'self' https://cdn.jsdelivr.net; "
    "img-src 'self' data:; "
    "frame-ancestors 'none'"
)


def load_token(cache_dir: Path) -> str:
    """Keep the CSRF token across restarts so that open editors can still save."""
    path = cache_dir / "csrf-token"
    if path.is_file():
        token = path.read_text(encoding="ascii").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    path.write_text(token, encoding="ascii")
    return token


def is_allowed_host(host_header: str, allowed: set[str]) -> bool:
    """Reject unknown domain names to block DNS rebinding. IP literals are safe."""
    try:
        hostname = urlsplit(f"//{host_header}").hostname or ""
    except ValueError:
        return False
    if hostname in allowed:
        return True
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return True


def create_app(
    root: Path,
    confirm_list: Path | None = None,
    allowed_hosts: list[str] | None = None,
    cache_dir: Path | None = None,
) -> Flask:
    app = Flask(__name__)
    cache_dir = cache_dir or Path.home() / ".cache" / "panixfiler"
    app.config.update(
        ROOT=root.resolve(),
        CACHE_DIR=cache_dir,
        CONFIRM_LIST=confirm_list and confirm_list.resolve(),
        CSRF_TOKEN=load_token(cache_dir),
    )
    allowed = {"localhost", socket.gethostname().lower()}
    allowed.update(h.lower() for h in allowed_hosts or [])

    @app.before_request
    def protect():
        if not is_allowed_host(request.host, allowed):
            abort(
                400,
                f"Host {request.host!r} is not allowed. Add it with --allowed-host.",
            )
        if request.method == "POST":
            sent = request.headers.get("X-CSRF-Token", "")
            if not secrets.compare_digest(
                sent.encode(), app.config["CSRF_TOKEN"].encode()
            ):
                abort(
                    403,
                    f"CSRF token mismatch for {request.method} {request.path}. Reload the page.",
                )

    @app.after_request
    def add_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        if response.mimetype == "text/html" and request.endpoint != "views.raw":
            response.headers["Content-Security-Policy"] = PAGE_CSP
        return response

    @app.context_processor
    def inject_token():
        return {"csrf_token": app.config["CSRF_TOKEN"]}

    @app.errorhandler(HTTPException)
    def api_error(error: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description), error.code
        return error

    @app.errorhandler(OSError)
    def os_error(error: OSError):
        message = error.strerror or str(error)
        if request.path.startswith("/api/"):
            return jsonify(error=message), 500
        return message, 500

    app.register_blueprint(views.bp)
    app.register_blueprint(api.bp)
    return app
