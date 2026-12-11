# Packaging

Build the app (from the project folder):

    powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1

The result is `dist\VideoDownloader\VideoDownloader.exe`. It has **no tools**: the
app downloads them on its first start (like the installer will). Add
`-WithTools` to copy your own `tools` folder in (offline tests) and `-Zip` to
also get a zip for trying it on another PC.

## Where things live

| What | Developing | Installed app |
|---|---|---|
| tools (yt-dlp, ffmpeg, deno) | `tools\` in the project | `tools\` in the install folder (downloaded on first start; `tools.json` records them) |
| logs | `logs\` in the project | `%LOCALAPPDATA%\VideoDownloader\logs` |
| settings, history | `%LOCALAPPDATA%\VideoDownloader` | the same |

## Changing the logo

Replace `app\ui\assets\app.ico` with your own icon file (a real `.ico` that
contains a 256x256 picture), then build again. The same file is used for the
exe, the window, the taskbar and the notifications. `scripts\make_icon.py`
draws the default one (needs Pillow; not needed to build).

## Version

`app\version.py` (`APP_VERSION`) is the only place to change it.

## The installer (Inno Setup)

1. `scripts\build.ps1` (without `-WithTools`), then
2. `powershell -ExecutionPolicy Bypass -File .\scripts\make_installer.ps1`

The result is `dist\installer\VideoDownloader-Setup-<version>.exe` and a
`.sha256` file with its checksum (the self-update will use it). It installs for
the current user only (no administrator prompt), into
`%LOCALAPPDATA%\Programs\Video Downloader` unless another folder is chosen.
The uninstaller asks whether to delete the settings, history and logs too
(default: keep). Installer look: change the pictures in `packaging\installer`.

## Releases

See `RELEASING.md` (what to upload to GitHub Releases, step by step).
