"""Only accept final media reported by yt-dlp during this invocation."""
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile


class DownloadError(RuntimeError):
    pass


def note(message, *, error=False):
    print(("::error::" if error and os.getenv("GITHUB_ACTIONS") else "") + message, flush=True)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write(message + "\n\n")


def failure_reason(log):
    msg = log.lower().replace("’", "'")
    if "sign in to confirm" in msg or "login required" in msg or "sign in to verify" in msg:
        return ("YOUTUBE_SIGN_IN_REQUIRED: YouTube requires verification on this machine. "
                "No video can be confirmed. Keep passwords and session cookies out of Actions. "
                "Use the authorized local option in README.md.")
    if "private video" in msg or "video is unavailable" in msg or "video unavailable" in msg:
        return "VIDEO_UNAVAILABLE: Check whether the selected video is publicly available."
    if "requested format is not available" in msg:
        return "FORMAT_UNAVAILABLE: The selected quality is unavailable. Try a supported resolution."
    if "http error 429" in msg:
        return "RATE_LIMITED: The service is limiting requests. Stop and try later."
    if "http error 403" in msg:
        return "ACCESS_DENIED: The remote service denied access to this media."
    if "ffmpeg" in msg and "not found" in msg:
        return "MISSING_FFMPEG: Install FFmpeg and ffprobe."
    if "timed out" in msg or "unable to download webpage" in msg:
        return "NETWORK_ERROR: The source did not respond."
    return "DOWNLOAD_FAILED: yt-dlp could not complete the request."


def inspect_media(path, *, audio_only=False):
    """Probe the stream and decode a sample. Reject empty files and sidecars."""
    if not path.is_file() or not path.stat().st_size or path.suffix.lower() in {".part", ".ytdl", ".tmp"}:
        raise DownloadError("INCOMPLETE_FILE: No complete media file.")
    kind = "a:0" if audio_only else "V:0"  # capital V excludes cover art
    result = subprocess.run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", kind,
        "-show_entries", "format=duration:stream=codec_name,width,height", "-of", "json", str(path)
    ], capture_output=True, text=True, timeout=50)
    try:
        data = json.loads(result.stdout)
        track = data["streams"][0]
        duration = float(data["format"]["duration"])
        if result.returncode or not math.isfinite(duration) or duration <= 0 or not track.get("codec_name"):
            raise ValueError
        if not audio_only and (track["width"] < 1 or track["height"] < 1):
            raise ValueError
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise DownloadError("INVALID_MEDIA: Missing or unreadable media stream.") from exc
    sample = subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-xerror", "-protocol_whitelist", "file",
        "-i", str(path), "-map", "0:" + kind, "-frames:a" if audio_only else "-frames:v",
        "1", "-f", "framemd5", "-"
    ], capture_output=True, text=True, timeout=60)
    if sample.returncode or not any(line.startswith("0,") for line in sample.stdout.splitlines()):
        raise DownloadError("INVALID_MEDIA: Could not decode a frame.")
    dimensions = "audio" if audio_only else f"{track['width']}x{track['height']}"
    return f"{dimensions}, {duration:.2f} s, {path.stat().st_size} bytes"


def download(args, directory, *, audio_only=False):
    root = Path(directory).resolve()
    root.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "completed.jsonl"
        # Explicitly listed files only. A pre-existing file, subtitle or log cannot pass the check.
        extra = ["--no-simulate", "--no-progress", "--no-colors", "--socket-timeout", "25",
                 "--print-to-file", "after_move:%(filepath)j", str(report)]
        result = subprocess.run([args[0], *extra, *args[1:]], stderr=subprocess.PIPE,
                                encoding="utf-8", errors="replace")
        if result.returncode:
            raise DownloadError(failure_reason(result.stderr))
        if not report.is_file():
            raise DownloadError("NO_OUTPUT: The request completed without a media file. Check any size limit.")
        paths = []
        for line in report.read_text(encoding="utf-8").splitlines():
            path = Path(json.loads(line)).resolve()
            if not path.is_relative_to(root):
                raise DownloadError("INVALID_OUTPUT: Unexpected destination.")
            if path not in paths:
                paths.append(path)
        if not paths:
            raise DownloadError("NO_OUTPUT: Missing completed downloads.")
        verified = [inspect_media(path, audio_only=audio_only) for path in paths]
        for details in verified:
            note("Verified media: " + details)
        return paths


def run(main):
    try:
        main()
    except (DownloadError, ValueError) as exc:
        note(str(exc) if isinstance(exc, DownloadError) else "INVALID_INPUT: " + str(exc), error=True)
        raise SystemExit(1) from None
    except FileNotFoundError:
        note("MISSING_TOOL: Check yt-dlp, ffmpeg, ffprobe and input files.", error=True)
        raise SystemExit(1) from None
    except subprocess.TimeoutExpired:
        note("TIMEOUT: Media inspection timed out.", error=True)
        raise SystemExit(1) from None
