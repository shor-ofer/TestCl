#!/usr/bin/env python3
"""Snapshot a directory tree into a single self-contained HTML file browser.

Usage:
  python3 filebrowser.py [ROOT] [-o OUT.html] [--max-depth N]
                         [--max-preview BYTES] [--no-preview] [--serve PORT]

Without --serve, writes a static HTML page (default: filebrowser.html) that
can be opened anywhere with no server. With --serve, regenerates the page on
every request and serves it on http://127.0.0.1:PORT/ for live browsing.
"""
import argparse
import html
import json
import os
import stat
import sys
import time
from pathlib import Path

SKIP_DIRS = {"/proc", "/sys", "/dev", "/run"}  # virtual or device filesystems
DEFAULT_PREVIEW = 64 * 1024


def is_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def scan(path: Path, depth: int, opts) -> dict:
    try:
        st = path.lstat()
    except OSError as e:
        return {"name": path.name or str(path), "type": "error", "error": str(e)}

    node = {
        "name": path.name or str(path),
        "size": st.st_size,
        "mtime": int(st.st_mtime),
        "mode": stat.filemode(st.st_mode),
    }

    if stat.S_ISLNK(st.st_mode):
        node["type"] = "link"
        try:
            node["target"] = os.readlink(path)
        except OSError:
            node["target"] = "?"
        return node

    if stat.S_ISDIR(st.st_mode):
        node["type"] = "dir"
        if str(path) in SKIP_DIRS:
            node["skipped"] = "virtual filesystem, not scanned"
            node["children"] = []
            return node
        if depth >= opts.max_depth:
            node["skipped"] = f"max depth {opts.max_depth} reached"
            node["children"] = []
            return node
        try:
            entries = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError as e:
            node["skipped"] = str(e)
            node["children"] = []
            return node
        node["children"] = [scan(p, depth + 1, opts) for p in entries]
        return node

    node["type"] = "file"
    if not opts.no_preview and stat.S_ISREG(st.st_mode):
        try:
            with open(path, "rb") as f:
                data = f.read(opts.max_preview + 1)
            if is_text(data[: opts.max_preview]):
                node["preview"] = data[: opts.max_preview].decode("utf-8", "replace")
                node["truncated"] = len(data) > opts.max_preview
            else:
                node["binary"] = True
        except OSError as e:
            node["error"] = str(e)
    return node


def build_html(root: Path, opts) -> str:
    tree = scan(root, 0, opts)
    tree["name"] = str(root)
    payload = json.dumps(tree).replace("</", "<\\/")
    template = (Path(__file__).parent / "template.html").read_text(encoding="utf-8")
    return (
        template.replace("__TITLE__", html.escape(str(root)))
        .replace("__GENERATED__", time.strftime("%Y-%m-%d %H:%M:%S"))
        .replace("__DATA__", payload)
    )


def serve(root: Path, opts):
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = build_html(root, opts).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    print(f"Serving {root} on http://127.0.0.1:{opts.serve}/ (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", opts.serve), Handler).serve_forever()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("-o", "--out", default="filebrowser.html")
    ap.add_argument("--max-depth", type=int, default=8)
    ap.add_argument("--max-preview", type=int, default=DEFAULT_PREVIEW)
    ap.add_argument("--no-preview", action="store_true", help="list files only, embed no contents")
    ap.add_argument("--serve", type=int, metavar="PORT")
    opts = ap.parse_args()

    root = Path(opts.root).resolve()
    if opts.serve:
        serve(root, opts)
        return
    Path(opts.out).write_text(build_html(root, opts), encoding="utf-8")
    print(f"Wrote {opts.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
