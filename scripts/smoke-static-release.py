#!/usr/bin/env python3
"""Serve the validated static archive on loopback and check distribution routes."""
import hashlib
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

ROUTES = {
    "/": ("index.html", "text/html"),
    "/jobs-done/": ("jobs-done/index.html", "text/html"),
    "/projects/": ("projects/index.html", "text/html"),
    "/other/": ("other/index.html", "text/html"),
    "/control-hud/": ("control-hud/index.html", "text/html"),
    "/miono-site.css": ("miono-site.css", "text/css"),
    "/miono-navigation.css": ("miono-navigation.css", "text/css"),
}

class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".apk": "application/vnd.android.package-archive"}

    def log_message(self, *_):
        pass

def require(ok, detail):
    if not ok:
        raise ValueError(detail)

def verify(root):
    require(root.is_dir(), "archive root is missing")
    routes = dict(ROUTES)
    for apk in sorted((root / "control-hud").glob("control-hud-*.apk")):
        if apk.is_file():
            path = apk.relative_to(root).as_posix()
            routes["/" + path] = (path, Handler.extensions_map[".apk"])
    require(len(routes) > len(ROUTES), "no public download in the candidate")
    opener = build_opener(ProxyHandler({}))
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(root))) as server:
        th = Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            for route, (file, mime) in routes.items():
                url = origin + route
                with opener.open(url, timeout=5) as response:
                    require(response.status == 200 and response.url == url, f"Unexpected status or redirect: {route}")
                    require(response.headers.get_content_type() == mime, f"Unexpected content type: {route}")
                    with (root / file).open("rb") as content:
                        expected = hashlib.file_digest(content, "sha256").digest()
                    require(hashlib.file_digest(response, "sha256").digest() == expected, f"Response does not match archive: {route}")
            for route in ("/control-feed/tasks.json", "/control-feed/owner.apk", "/private-control/"):
                try:
                    with opener.open(origin + route, timeout=5):
                        raise ValueError(f"Private path serves content in public archive: {route}")
                except HTTPError as err:
                    if err.code != 404:
                        raise
                    err.close()
        finally:
            server.shutdown()
            th.join(timeout=5)
    print(f"PASS: {len(routes)} served routes match the archive; private routes are absent.")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: smoke-static-release.py <validated site directory>")
    try:
        verify(Path(sys.argv[1]).resolve())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
