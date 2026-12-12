# Video Downloader

A simple Windows app to download videos and audio for personal, offline use.
It has a download queue with pause and resume, playlists, a choice of video or
audio formats, a speed limit and notifications. It is a friendly window around
[yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org/).

## Install

1. Open the [latest release](../../releases/latest) and download
   `VideoDownloader-Setup-<version>.exe`.
2. Run it. It installs for your user only, so there is no administrator prompt.
   The installer is not digitally signed, so Windows may show an "unknown
   publisher" notice.
3. On the first start the app downloads yt-dlp, FFmpeg and Deno from their
   official pages (about 150 MB, once) and checks each file against its
   published checksum.

The app can update itself from the About page, but only when you click.

## Privacy and safety

- No account, no cookies, and no data about you are sent anywhere. The app only
  talks to the video site you ask for and to GitHub (updates and the tools).
- A "Direct" connection choice exists for updates and tool downloads; read its
  note before using it together with a VPN.
- The app does not bypass DRM or any site's access checks. Download only what
  you have the right to download.

## Build from source

Needs Windows, Python 3.12 or newer and, for the installer,
[Inno Setup 6](https://jrsoftware.org/isinfo.php).

```
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m app.main
```

Put `yt-dlp.exe`, `ffmpeg.exe`, `ffprobe.exe` and `deno.exe` in a `tools` folder
when running from source (the packaged app downloads them itself). To build the
installer see [packaging/README.md](packaging/README.md); to publish a release
see [packaging/RELEASING.md](packaging/RELEASING.md).

## Licence

MIT, see [LICENSE](LICENSE). Third-party software: see
[THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt).
