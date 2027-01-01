from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from checked_download import DownloadError, download, failure_reason, inspect_media


class MediaChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def clip(self):
        path = self.root / "sample.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=160x90:rate=10", "-an", "-t", "1", "-c:v", "mpeg4", str(path)], check=True)
        return path

    def test_real_stream(self):
        path = self.clip()
        self.assertIn("160x90", inspect_media(path))
        with self.assertRaises(DownloadError):
            inspect_media(path, audio_only=True)

    def test_reject_incomplete_files(self):
        for name, data in [("empty.mp4", b""), ("login.mp4", b"<html>Sign in</html>"),
                           ("data.part", b"123"), ("title.description", b"metadata")]:
            path = self.root / name
            path.write_bytes(data)
            with self.assertRaises(DownloadError):
                inspect_media(path)

    def test_access_errors(self):
        for log, code in [("Sign in to confirm you’re not a bot", "YOUTUBE_SIGN_IN_REQUIRED"),
                          ("This video is unavailable", "VIDEO_UNAVAILABLE"),
                          ("HTTP Error 403", "ACCESS_DENIED"), ("HTTP Error 429", "RATE_LIMITED")]:
            self.assertTrue(failure_reason(log).startswith(code))

    def test_stale_file_is_ignored(self):
        self.clip()
        with patch("checked_download.subprocess.run", return_value=subprocess.CompletedProcess([], 0, stderr="")):
            with self.assertRaisesRegex(DownloadError, "NO_OUTPUT"):
                download(["yt-dlp"], self.root)

    @unittest.skipUnless(shutil.which("yt-dlp"), "yt-dlp is required on the CI runner")
    def test_local_http_roundtrip(self):
        # Real transfer of a generated silent test pattern. No external service is contacted.
        sample = self.clip()
        handler = partial(SimpleHTTPRequestHandler, directory=str(self.root))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                folder = self.root / "downloads"
                url = f"http://127.0.0.1:{server.server_port}/sample.mp4"
                with patch("checked_download.note") as note:
                    paths = download(["yt-dlp", "--ignore-config",
                                      "-o", str(folder / "clip.%(ext)s"), "--", url], folder)
                note.assert_called_once()
                self.assertEqual(len(paths), 1)
                self.assertEqual(paths[0].read_bytes(), sample.read_bytes())
            finally:
                server.shutdown()
                worker.join()
