"""PanixFiler: a self-hosted file server and web app."""

from argparse import ArgumentParser
from pathlib import Path

from rich.console import Console
from waitress import serve

from .app import create_app

print = Console(width=256).print

# Waitress limits request bodies to 1 GiB by default, which is too small for videos.
MAX_BODY_BYTES = 1 << 40
# The default of 4 is soon used up by thumbnail creation and file transfers.
THREADS = 16


def main() -> None:
    parser = ArgumentParser(prog="panixfiler", description="Self-hosted file server.")
    parser.add_argument("root", type=Path, help="Directory to serve.")
    parser.add_argument("--host", default="127.0.0.1", help="Address to listen on.")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on.")
    parser.add_argument(
        "--allowed-host",
        action="append",
        default=[],
        help="Extra host name that clients may use to reach the server (repeatable).",
    )
    parser.add_argument(
        "--confirm-list",
        type=Path,
        help="Text file of names or glob patterns that need confirmation on upload.",
    )
    args = parser.parse_args()

    if not args.root.is_dir():
        parser.error(f"Not a directory: {args.root}")
    if args.confirm_list and not args.confirm_list.is_file():
        parser.error(f"Not a file: {args.confirm_list}")

    app = create_app(
        root=args.root,
        confirm_list=args.confirm_list,
        allowed_hosts=[args.host, *args.allowed_host],
    )
    print(
        f"[green]\\[Serving][/green] {args.root.resolve()} at http://{args.host}:{args.port}/",
        highlight=False,
    )
    serve(
        app,
        host=args.host,
        port=args.port,
        threads=THREADS,
        max_request_body_size=MAX_BODY_BYTES,
    )
