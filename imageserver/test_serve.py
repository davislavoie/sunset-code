"""The image server serves photos and nothing else. Run: python -m unittest imageserver.test_serve"""

import http.client
import http.server
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from imageserver import serve


class PhotosOnly(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        root = Path(self.dir.name, "pics")
        (root / "cam").mkdir(parents=True)
        (root / "cam" / "07_sunset.jpg").write_bytes(b"jpg")
        (root / "cam" / "notes.txt").write_text("private")
        Path(self.dir.name, "outside.jpg").write_bytes(b"not served")
        cwd = os.getcwd()
        os.chdir(root)  # the handler serves the current folder, as in the container
        self.addCleanup(os.chdir, cwd)
        patch = mock.patch.object(serve, "ROOT", root.resolve())
        patch.start()
        self.addCleanup(patch.stop)
        serve.PhotosOnly.log_message = lambda *a: None
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), serve.PhotosOnly)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        conn.request("GET", path)
        resp = conn.getresponse()
        resp.read()
        conn.close()
        return resp.status, resp.getheader("Cache-Control")

    def test_a_photo_is_served_and_cached(self):
        self.assertEqual(self.get("/cam/07_sunset.jpg"), (200, "public, max-age=31536000, immutable"))

    def test_folders_other_files_and_escapes_are_404_and_not_cached(self):
        for path in ("/", "/cam/", "/cam/notes.txt", "/../outside.jpg", "/cam/%2e%2e/%2e%2e/outside.jpg", "/cam/missing.jpg"):
            self.assertEqual(self.get(path), (404, None), path)


if __name__ == "__main__":
    unittest.main()
