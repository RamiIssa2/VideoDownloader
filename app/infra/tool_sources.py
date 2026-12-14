"""Where the tools come from. The only file to change if a download page moves.

Everything is on the tools' official GitHub release pages. Each download is
checked against the checksum that the same release publishes."""

# yt-dlp: the program itself, and the list of its hashes (same release).
YTDLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
YTDLP_SUMS_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
YTDLP_FILE = "yt-dlp.exe"

# deno: a zip with deno.exe, and the hash file that belongs to the zip.
DENO_NAME = "deno-x86_64-pc-windows-msvc.zip"
DENO_URL = f"https://github.com/denoland/deno/releases/latest/download/{DENO_NAME}"
DENO_SUM_URL = DENO_URL + ".sha256sum"

# ffmpeg: the "shared" LGPL build of BtbN (ffmpeg.exe and ffprobe.exe share
# their libraries, so it is about half the size of a static build). The file
# name carries the version, so the newest one is found from the release list.
FFMPEG_RELEASE_API = "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/tags/latest"
FFMPEG_NAME_PATTERN = r"^ffmpeg-n(\d+)\.(\d+)-latest-win64-lgpl-shared-\1\.\2\.zip$"
FFMPEG_SUMS_NAME = "checksums.sha256"
FFMPEG_SKIP = ("ffplay.exe",)       # files of the zip's bin folder we don't need

# deno's newest version number (the zip's name has none).
DENO_RELEASE_API = "https://api.github.com/repos/denoland/deno/releases/latest"

# The oldest version of each tool that the app works with. The app checks the
# installed tools against this and asks for "Update tools" if one is older.
# Raise a number here when a new feature needs a newer tool. yt-dlp has its
# own update buttons, so it is not listed.
MINIMUM_VERSIONS = {"ffmpeg": "6.0.0", "deno": "2.0.0"}

# Shown before downloading (megabytes, approximately).
APPROX_MB = {"yt-dlp": 23, "ffmpeg": 80, "deno": 42}
