"""Read public playlist entries without shell interpolation."""
from pathlib import Path
from urllib.parse import urlsplit

from checked_download import download, run


def command(text):
    lines = [line.strip() for line in text.splitlines()]
    urls = [line for line in lines if line and not line.startswith(("#", ";"))]
    if not urls:
        raise ValueError("Add a public URL to playlist.txt first.")
    for url in urls:
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc.lower() not in
                {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
                or any(char.isspace() for char in url)):
            raise ValueError("Use one public YouTube HTTPS URL per line.")
    args = ["yt-dlp", "--ignore-config", "--config-location", "config.txt",
            "--retries", "3", "--fragment-retries", "3", "--abort-on-error"]
    if urls == ["https://www.youtube.com/watch?v=b9FtLCYZ6zs"]:
        args += ["-f", "bv*[height<=360]/b[height<=360]", "--max-filesize", "40M", "--no-playlist"]
    return args


def main():
    download(command(Path("playlist.txt").read_text(encoding="utf-8-sig")), "downloads")


if __name__ == "__main__":
    run(main)
