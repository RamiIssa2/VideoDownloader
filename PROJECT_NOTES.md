# Video Downloader: Project Notes

Last updated: 2026-11-27

This file is the shared record for the project. Update it after each milestone or decision.

## 1. Context
- **OS:** Windows 11
- **Editor:** PyCharm
- **Project folder (suggested):** `C:\Dev\VideoDownloader`
- **File access:** Files are saved manually and attached in chat.
- **Repository:** https://github.com/RamiIssa2/VideoDownloader (**public**). Keep personal details, secrets, cookies and unredacted logs out of it.
- **Developer:** Experienced in software and AI; first time vibe coding with Claude
- **Goals:** Build a complete project, and see how we work together.
- **Users:** Personal use
- **Use:** Offline viewing only. No reuploading.

## 2. Requirements

### Core
- [ ] Choose the download folder
- [ ] Rename the file before downloading
- [ ] Choose video quality
- [ ] Download video with audio, audio only, or video without audio
- [ ] Resume after an internet disconnection instead of restarting
- [ ] Download single videos or whole playlists, depending on the link
- [ ] Clean, user-friendly UI that is easy to update
- [ ] Internal logs I can access: errors, warnings and failures
- [ ] English interface
- [ ] Dark theme by default, changeable in Settings (Dark, Light; "Follow Windows" suggested as a third option)

- [ ] As few requests to YouTube as practical (expected use: 1-2 downloads a day; single videos, rarely a playlist)

### Future
- [ ] More sidebar options (the layout must allow for this from the start)
- [ ] Detect the website and show its icon next to the link field
- [ ] Choose the video or audio file format
- [ ] Support and test other websites

## 3. Stack (accepted when we started setup)

| Part | Choice | Reason |
|---|---|---|
| Language | Python 3.14 (64-bit), in `.venv` | In bugfix support until it moves to security fixes only; end of life 2030-10 |
| UI | PySide6 (Qt) | Suits a sidebar, multiple pages, a queue and theming |
| Download engine | `yt-dlp.exe`, run as a separate process | Can be updated without rebuilding the app |
| Media processing | FFmpeg and ffprobe | Merging and conversion |
| JavaScript runtime | Deno | Used by yt-dlp for YouTube |
| Saved data | JSON for settings, SQLite for the queue | Queue survives app restarts |
| Logging | Python `logging` with rotating files | Limits log size |
| Tests | pytest | Tests logic separately from the UI |
| Packaging | PyInstaller, folder build first | Target PCs won't need Python |
| Version control | Git (GitHub optional) | History and rollback |

Alternative considered: C# with WPF or WinUI 3. It gives a Windows-focused app, but yt-dlp would still run as an external process.

External tools live in `tools\` as `yt-dlp.exe`, `ffmpeg.exe`, `ffprobe.exe` and `deno.exe`. No PATH changes. The app will pass their locations explicitly (`--ffmpeg-location`, `--js-runtimes deno:<path>`). Deno must be 2.3.0 or newer.

## Environment (verified 2026-11-26)
| Item | Status |
|---|---|
| Python | 3.14.10 in `.venv`. Older 3.8.10 and 3.11 kept for other projects |
| PySide6 | 6.12.0 installed; app window opens. Full `PySide6` package is installed locally; `requirements.txt` now uses `PySide6-Essentials` |
| Git | 2.52.0.windows.1; branch `main`, pushed to GitHub and tracking `origin/main` |
| yt-dlp | 2026.11.23 in `tools\` |
| FFmpeg and ffprobe | N-129278-g6e839cf771-20261124 in `tools\` |
| Deno | 2.9.8 in `tools\` |
| PyCharm | 2025.2.3; uses `.venv` (confirmed) |
| Terminal | Windows PowerShell 5.1 |
| Network | Downloads can be slow or get interrupted; test resume carefully |

## 4. Architecture

    app/
      main.py
      ui/        main window, sidebar, pages, widgets, theme
      core/      download models, queue, settings (no UI code)
      engine/    yt-dlp process, progress parsing, error classification
      sites/     website detection and per-site behavior
      infra/     logging, storage, paths
    tests/
    tools/       external binaries (not committed to Git)

Rules:
- The UI never calls yt-dlp directly; it goes through `core`.
- Downloads must not freeze the UI.
- Each sidebar item is its own page.

## 5. Design notes
- **Download (Milestone 1):** one yt-dlp run, plus one extra attempt after 10 s for network or timeout errors only (yt-dlp also retries 5 times). Partial files go in `<folder>\.incomplete\<link hash>`. Default name is `title [id]`. Never overwrite. Stop after 10 minutes without output.
- **Requests:** One yt-dlp run per user action (it makes several web requests). No background polling or automatic checks. No automatic retry after bot-check or rate-limit errors. Never switch connection mode automatically. Limit network retries; reuse details already read where safe; leave yt-dlp's cache on. Add pauses between playlist items.
- **Resume:** Keep partial files and use yt-dlp's continue and retry options. The app also needs its own waiting and retry logic, plus a saved queue. On retry, run again from the original page link, with the same folder, name and format, because media links can expire. Resuming depends on server and format support, so test it, especially for live streams.
- **Cancel or pause:** Stop the whole process tree, including FFmpeg. Pause keeps partial files.
- **Filenames:** Remove characters Windows doesn't allow, handle reserved names and long paths, and don't silently overwrite files.
- **Playlists:** Let me choose the folder name, a naming pattern and which items to download. One failed item must not stop the rest. A link containing both a video and a playlist should prompt me to choose.
- **Quality:** Offer only what is available for that link. High qualities often come as separate video and audio streams that need merging. For playlists, use "best available up to" a chosen quality.
- **Updates:** Provide a way to update yt-dlp, since website changes can break downloads.
- **Logs:** View, filter and open the log folder from the app. Remove cookies, tokens and signed URL details.
- **Scope:** No DRM bypassing. Download where I have permission or the terms and license allow it; YouTube's terms restrict downloading.
- **Sharing:** Check the licenses of bundled components before sharing the app.

## 6. Plan
| # | Milestone | Done when |
|---|---|---|
| 0 | Setup: tools, virtual environment, Git, project skeleton | All tool versions print and an empty window opens |
| 1 | Engine and logging, no full UI | A single video's details are read and it downloads; errors are logged |
| 2 | Basic UI with sidebar | Link, folder, filename and progress work without freezing |
| 3 | Quality and the three download modes | Each mode produces the correct streams |
| 4 | Resume and queue | A download continues after a disconnect and an app restart |
| 5 | Playlists | Item selection works and failures are isolated |
| 6 | Log viewer, settings, yt-dlp updates, UI polish | Everything is usable from the app |
| 7 | Packaging | Runs on a Windows PC without Python installed |
| 8 | Future features | Site icons, format choice, more websites |

Basic logging and tests start in Milestone 1 and grow with each milestone.

## 7. Progress
- [x] Gathered requirements
- [x] Drafted stack, architecture and plan
- [x] Stack accepted
- [x] Project folder created, opened in PyCharm, notes saved there
- [x] Checked existing tools
- [x] Python 3.14 `.venv`, external tools and `git init` verified
- [x] Starter skeleton and empty window code provided (runs with no errors, shows dark on this PC)
- [x] Milestone 0 complete: PySide6 installed, window opens, first commit
- [x] Cleanup committed and project pushed to GitHub
- [x] GitHub history cleaned (reported done; earlier commit IDs no longer apply)
- [x] Milestone 1, step 1 verified on my PC
  - [x] 26 tests pass (Python 3.14.10, pytest 9.2.0)
  - [x] Invalid link is reported and logged
  - [x] `info` reads a Wikimedia Commons video (first try timed out and was reported as NETWORK; second worked)
  - [x] YouTube details through the app work with `--direct` (system proxy hit the bot check earlier). Download not yet tested
- [x] Connection option (`--direct`), fewer requests, vertical quality fix: verified on my PC (34 tests; YouTube `info --direct` listed 144p-1080p; Wikimedia works with system proxy). Commit `1c0d6fb` (includes step 1 code), pushed
- [x] Milestone 1 complete (step 2 verified on my PC with Wikimedia; commit `9f086ca`, pushed)
  - [x] 61 tests pass; custom name; existing file not overwritten
  - [x] Stopped twice with Ctrl+C and finished on the third run (confirmed: it continued, not restarted)
  - [x] Finished despite Wi-Fi off for a few seconds (long outage not tested)
  - [ ] Not yet tested with real downloads: separate video and audio merged by FFmpeg
- [ ] Milestone 2: window with sidebar (code provided; GUI and `--load-info-json` not yet run for real)

Code: `app/main.py`; `app/ui/` (window, pages, theme, job runner); `app/core/` (models, session, file names, formatting); `app/engine/` (errors, process runner, yt-dlp wrapper); `app/infra/` (paths, settings, logs); `app/cli.py`; `tests/`.

Commands (from the project root, using `.\.venv\Scripts\python.exe`):
- App: `-m app.main`
- Video details: `-m app.cli info "<link>"` (add `--direct` to skip the system proxy)
- Download: `-m app.cli download "<link>" [--folder PATH] [--name NAME] [--max-quality P] [--direct]`
- Tests: `-m pytest` (install with `-m pip install -r requirements-dev.txt`; pytest 9.2.0)

Dependencies: `requirements.txt` = needed to run the app; `requirements-dev.txt` = that file plus development tools.

Logs: `logs\app.log`, 1 MB per file plus 5 backups.

## 8. Next steps
1. Extract `milestone2.zip`, run tests (expect 75 passed).
2. Run `python -m app.main` and test the window (Get details, Stop/Resume, Cancel, close during download, Direct).
3. Commit and push.
4. Milestone 3: quality choice and download types (includes testing FFmpeg merging).

Pending, not blocking: GitHub Support request to enable private repositories (not confirmed sent).

## Milestone 2 design (approved with changes)
- Sidebar: Download, Settings (placeholder)
- Get details button; file name prefilled with the video title (editable). Nothing is requested just by pasting
- Download reuses the fetched details (if under 30 minutes old) through `--load-info-json`; the temporary file is deleted afterwards; retries and Resume use the link
- Connection is inside collapsible Advanced settings; starts as System proxy; current choice shown when collapsed
- One Stop/Resume button; Cancel deletes only that download's partial files (asks first)
- A failed download can be resumed or cancelled
- Closing during a download asks first and keeps partial files. A paused download is not remembered after restart (Milestone 4)
- Download folder saved in `%LOCALAPPDATA%\VideoDownloader\settings.json`
- Dark theme only for now, styles in `app/ui/theme.py`
- Logic lives in `app/core/session.py` (tested without Qt); `app/ui/` stays thin

## 9. Open questions
- Arabic may be added later (undecided). For now, keep UI text translatable (Qt `tr()`) and use layouts that can mirror for right-to-left. No Arabic work yet.
- Keep theme styles in one place so themes are easy to switch and change.

## 10. How we work
- One small, testable step at a time.
- I run the code on my PC and share results, with full error messages.
- Mark features done only after they pass a test on my PC.
- In a new chat, attach this file and the relevant code (or all of it if small). Use the latest versions.
- Claude provides the updated version of this file at the end of **every response**, and I replace my local copy.

## 11. Known issues
- The window's dark look on this PC is not the app's own theme; the dark theme and theme setting are still to be built.

Fixed: the first `.gitignore` patterns (e.g. `downloads/`, `tools/`) also matched same-named folders inside `app`; they are now limited to the project root.
- Log redaction is a safety net: review logs before sharing (e.g. other sites may put tokens in URL paths).
- Error categories rely on yt-dlp's message wording, which can change.
- A link to both a video and a playlist currently reads only the video; the choice prompt comes in Milestone 5.
- YouTube bot check (2026-11-27). A verbose run reached YouTube and still got `LOGIN_REQUIRED`, with tools and Deno detected. Network reputation is a possible cause, not confirmed.
- Using account cookies with yt-dlp risks a temporary or permanent account ban. Never commit or share cookies or unreviewed verbose output.
- `youtube:skip=hls` hides HLS-only formats (e.g. some live streams).
- YouTube can offer many dubbed audio tracks (and DRC variants). Audio selection must prefer the original track (Milestone 3).
- Custom names replace `%` and `$` with `_`; folders containing them are rejected.
- Resume has only had basic testing; the app does not yet show whether a download resumed. Waiting for the connection and a saved queue come in Milestone 4.

## 12. Decision log
| Date | Decision |
|---|---|
| 2026-11-25 | Target Windows; personal use; offline viewing |
| 2026-11-25 | English for now; dark theme by default, selectable in Settings; PyCharm as editor |
| 2026-11-25 | Accepted the stack; use Python 3.14; keep external tools in `tools\` |
| 2026-11-26 | Pinned PySide6 6.12.0; root-only ignore rules |
| 2026-11-27 | Milestone 0 done; back up to a private GitHub repository; switch to PySide6-Essentials |
| 2026-11-27 | Repository is public for now (private could not be selected); personal details trimmed from notes |
| 2026-11-27 | Chose to clean repository history before adding more code |
| 2026-11-27 | Engine uses `--ignore-config` and only the bundled Deno; logs stay in `logs\` during development |
| 2026-11-27 | Never use the main Google account for cookies; always pass an explicit Firefox profile path |
| 2026-11-27 | No browser or account cookies (account risk not accepted); YouTube is currently blocked, so continue development with another permitted source |
| 2026-11-28 | yt-dlp follows the Windows system proxy by default; a direct run read a YouTube title. Engine change not yet made |
| 2026-11-28 | Alternatives reviewed (browser traffic capture, screen recording, third-party site as middleman); recommendation: stay with yt-dlp. Awaiting my decision |
| 2026-11-28 | Stay with yt-dlp; add opt-in direct connection (system proxy stays default); minimize requests |
| 2026-11-28 | Milestone 2 layout: collapsible advanced settings, Stop/Resume toggle, Cancel, prefilled file name |
