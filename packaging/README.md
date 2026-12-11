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
