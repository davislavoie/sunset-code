"""The image server: serves the photos under the current folder (.jpg/.png only) and nothing else.

Unlike `python -m http.server` it never lists a folder or serves other files, so browsing :8080 can't map or
download the rest of the Pictures folder (audit 2026-12-26, item 6). Stored capture urls point here.
"""
import http.server
import sys
from pathlib import Path

ROOT = Path.cwd().resolve()
PHOTOS = (".jpg", ".jpeg", ".png")


class PhotosOnly(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        path = Path(self.translate_path(self.path)).resolve()
        if not path.is_relative_to(ROOT) or path.suffix.lower() not in PHOTOS or not path.is_file():
            self.send_error(404)
            return None
        return super().send_head()

    def end_headers(self):
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")  # a photo never changes
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    http.server.ThreadingHTTPServer(("", port), PhotosOnly).serve_forever()
