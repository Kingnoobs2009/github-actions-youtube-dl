import unittest
from playlist import command


class Playlists(unittest.TestCase):
    def test_sample(self):
        args = command("# sample\nhttps://www.youtube.com/watch?v=b9FtLCYZ6zs\n")
        self.assertIn("--max-filesize", args)

    def test_user_playlist(self):
        args = command("https://youtu.be/example1234\nhttps://www.youtube.com/watch?v=example5678")
        self.assertIn("--config-location", args)
        self.assertNotIn("--max-filesize", args)

    def test_reject_invalid(self):
        for line in ["", "  # test", "abc", "https://youtu.be:9090/a", "https://user@youtube.com/",
                     "https://youtube.com/x https://example.com/"]:
            with self.assertRaises(ValueError):
                command(line)
