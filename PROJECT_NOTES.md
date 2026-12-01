# Video Downloader: Project Notes

Last updated: 2026-12-01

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
- [x] Choose the download folder
- [x] Rename the file before downloading
- [x] Choose video quality
- [x] Download video with audio, audio only, or video without audio
- [x] Resume after an internet disconnection instead of restarting (see known issues for limits)
- [ ] Download single videos or whole playlists, depending on the link
- [ ] Clean, user-friendly UI that is easy to update
- [ ] Internal logs I can access: errors, warnings and failures
- [ ] English interface
- [ ] Dark theme by default, changeable in Settings (Dark, Light; "Follow Windows" suggested as a third option)

- [ ] As few requests to YouTube as practical (expected use: 1-2 downloads a day; single videos, rarely a playlist)

### Future
- [ ] More sidebar options (the layout must allow for this from the start)
- [ ] Detect the website and show its icon next to the link field
- [ ] Select Direct automatically for YouTube links: opt-in setting, off by default, with the IP address warning; clearly shown when applied and changeable per download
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
    scripts/     developer tools (local test server)
    tests/
    tools/       external binaries (not committed to Git)

Rules:
- The UI never calls yt-dlp directly; it goes through `core`.
- Downloads must not freeze the UI.
- Each sidebar item is its own page.

## 5. Design notes
- **Download (Milestone 1):** one yt-dlp run, plus one extra attempt after 10 s for network or timeout errors only (yt-dlp also retries 5 times). Partial files go in `<folder>\.incomplete\<link hash>`. Default name is `title [id]`. Never overwrite. Stop after 10 minutes without output.
- **Requests:** One yt-dlp run per user action (it makes several web requests). No background polling or automatic checks. No automatic retry after bot-check or rate-limit errors. Never switch connection mode automatically unless I have turned on a setting for it. Limit network retries; reuse details already read where safe; leave yt-dlp's cache on. Add pauses between playlist items.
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
| 4 | Resume after disconnects and restarts | One saved download continues after a disconnect and an app restart |
| 5A | Downloads page and history | Downloads are controlled from a table; history is saved |
| 5B | Queue and queue warnings | Several downloads run one after another, safely |
| 5C | Search and filters | The list can be searched and filtered |
| 6 | Playlists | Item selection works and failures are isolated |
| 7 | Log viewer, settings, yt-dlp updates, UI polish | Everything is usable from the app |
| 8 | Packaging | Runs on a Windows PC without Python installed |
| 9 | Future features | Site icons, format choice, more websites |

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
- [x] Milestone 2 complete: window with sidebar (committed and pushed)
  - [x] YouTube Get details has worked with both connection options in testing (download not tested)
  - [x] 75 tests and window tests 1-7 pass on my PC; YouTube Get details works with Direct (no YouTube download)
  - [x] Spacing between fields and buttons: approved
  - [ ] Check the log to confirm fetched details were reused without "The info failed to download"
- [x] Sources and staged pages: 97 tests and window tests 1-10 pass (including safe overwrite); committed and pushed
  - [x] Longer Direct warning (VPN advice): verified, committed and pushed
- [x] Milestone 3 complete (2026-11-28; committed and pushed)
  - [x] 123 tests pass; types, qualities, size estimate and Rename/Overwrite work with the local stream
  - [x] Video with audio, audio only and silent video play; the `.mp4` still plays after the audio-only download
  - [x] FFmpeg merge confirmed at 720p (FFprobe: 1280x720 video and an audio stream). The earlier 640x360 file came from a 360p overwrite test (matches the log)
  - [x] Overlapping warning fixed; the page scrolls
  - [ ] Real YouTube download not tested
- [x] Milestone 4 complete (tested 2026-11-29; committed and pushed)
  - [x] 152 tests and resume tests 1-8 pass on my PC (test 2 passed with Direct; see the HTTP 503 issue)
  - [x] Logs show: countdown retry 15 s after a failure; a missing stream stops Resume; the internet download finished after resuming
  - [x] HTTP 502/503/504 fix: 168 tests and tests A-C pass on my PC (including the original System proxy case); committed and pushed
  - [ ] Real YouTube download and long outage not tested
- [x] Milestone 5A complete (tested 2026-12-01): 222 tests and tests 0-9 pass on my PC; committed and pushed. I like the table look
  - [ ] Combined progress for separate video and audio not yet watched on a slow connection
- [x] 5A fixes A-C pass on my PC; committed and pushed
- [ ] Details window warning: cause found, fix built, not yet tested on my PC

Code: `app/main.py`; `app/ui/` (window, download area, shared page flow, `widgets/`, theme, job runner); `app/sites/` (`base.py`, `registry.py`, `pages.py`, `video_link/` and `youtube/`, each with `rules.py` and `page.py`); `app/core/`; `app/engine/`; `app/infra/`; `app/cli.py`; `tests/`.

Commands (from the project root, using `.\.venv\Scripts\python.exe`):
- App: `-m app.main`
- Video details: `-m app.cli info "<link>"` (add `--direct` to skip the system proxy)
- Download: `-m app.cli download "<link>" [--folder PATH] [--name NAME] [--type video|audio|video-only] [--max-quality P] [--direct]`
- Tests: `-m pytest` (install with `-m pip install -r requirements-dev.txt`; pytest 9.2.0)

Dependencies: `requirements.txt` = needed to run the app; `requirements-dev.txt` = that file plus development tools.

Logs: `logs\app.log`, 1 MB per file plus 5 backups.

## 8. Next steps
1. Apply `warningfix.zip`, run the tests (expect 231), run `scripts\dialog_probe.py` again (first section) and check D by hand.
2. If it passes: delete the script, commit and push. Then confirm the 5B details and build it.

Pending, not blocking: GitHub Support request to enable private repositories (not confirmed sent).

## 5A fixes (2026-12-01; items 1-3 and 5 verified and pushed)
1. All dropdowns: no visible box around the arrow. The style is global (`app/ui/theme.py`), so new dropdowns get it too. The arrow is now the app's own image in `app/ui/assets/` (4 PNG files, normal and disabled; fixed colors, so a light theme will need its own). Packaging (M8) must include this folder.
2. Details: space between the link field and Copy link.
3. Sizes and speeds use B, KiB, MiB or GiB as suitable.
4. `QWindowsWindow::setGeometry` warning (fix awaiting test). The first fix (delaying the resize) didn't help. A temporary script run on my PC showed the hidden warning text reserving 16 px but needing 18 once shown, so the window's minimum height changed during the resize. Likely reason (inferred): it was measured before the theme font was applied. Fix: wrapped labels apply the theme before measuring (`app/ui/widgets/common.py`). If it fails, the fallback that gave no warning in the script is to keep space for the warning (leaves a small gap).
5. Logs: `yt-dlp finished` may show a path in `.incomplete` (before the move); `Download finished, file is at` shows the final path. The earlier path saved in the list was already the final one (from the code).

Not checked in Claude's environment (no real Qt): dropdown appearance, Details spacing, the warning.

### Fix checks
- A: every dropdown (source, download type, quality, advanced connection, Details connection): arrow visible and sharp, no box around it, clicking the arrow opens the list; a disabled one (Details of a finished download) has a dimmer arrow.
- B: Details: gap between the link field and Copy link.
- C: internet download of a permitted file: slow speeds show in KiB/s.
- D: restart the app, open Details of a paused download, switch Direct and System proxy several times: the window fits its text, with no terminal warning.

## Milestone 5A (built and verified 2026-12-01)
Checked in Claude's environment: 222 tests, and the window logic against a Qt stand-in. Not checked: the real window and icons, Windows (Recycle Bin, Explorer), and real yt-dlp (file-name check, per-stream progress, stop at 429).
- `app/core/manager.py` (all downloads), `table_view.py` (cell contents), `combine.py` (combined progress), `messages.py`
- `app/infra/history.py`: `%LOCALAPPDATA%\VideoDownloader\downloads.db`; imports and removes the old `pending.json`
- `app/ui/downloads_page.py`, `dialogs.py`, `downloads_controller.py`, `icons.py`; `download_flow.py` now only prepares new downloads
- File-name check: yt-dlp with `--simulate` on the fetched details, with an unusable proxy so it can't reach a website
- 429: yt-dlp is stopped when an error, warning or retry line reports it

### 5A tests
Test server: `.\.venv\Scripts\python.exe scripts\flaky_server.py "$env:TEMP\vdtest"`; link `http://127.0.0.1:8000/manifest.mpd`, Video link, Direct.
0. (Optional, before extracting) Pause a download in the old version and close; after installing it appears paused.
1. Layout: opens on Downloads; empty message; New download and Back; nothing cut off or overlapping.
2. Download "a": returns to the list; row Complete with globe badge; Open file, folder, Details and Copy link work.
3. Same name "a" again: popup before downloading; Rename keeps the old file; then name "a" again, Overwrite works. Audio only twice with name "b": the second asks before downloading.
4. Wikimedia (check its license), usual connection: pause midway (grey bar, percent, size, dashes); New download disabled with reason; close and reopen: still paused with percent; Resume; finishes and plays. Also close during a download: confirm, reopen paused.
5. While paused: Details connection change; X then Close keeps it; X then Cancel download removes it.
6. Auto-retry on, name "c": Get details, `fail.txt` 503, Download: "Retrying in"; retry icon popup pauses countdown; Stop retrying gives Error; clicking Error offers Retry and Start again; remove `fail.txt`, Retry finishes.
7. Name "d": Get details, `fail.txt` 429, Download: stops within seconds, one or two 429 requests in the server window, no countdown, See more mentions an hour. Remove `fail.txt`; Retry finishes.
8. Bin icon: Remove from list keeps the file; Delete file puts it in the Recycle Bin. Rename a file in Explorer: File not found; bin offers only Remove from list.
9. Settings: history off, press Close (entries kept); download "e"; reopen: "e" gone, older kept. History on; Clear history asks and keeps files.

## Fix: HTTP 502/503/504 (done and verified 2026-11-30)
Found in resume test 2: on System proxy, with the local test server stopped, yt-dlp got HTTP 503 (almost certainly from the proxy, since the server wasn't running). The app classed it as UNKNOWN, so no automatic retry started.
1. 502, 503 and 504 mean "The server or proxy is temporarily unavailable." 429 stays "rate limited" with no retry by the app (including when found only in a missing fragment's retry messages).
2. Sources other than YouTube: retried like network errors.
3. YouTube, for these errors: no quick retry; with auto-retry on, at most 2 retries (1 and 5 min; they also count toward the overall 5); off, none. Other YouTube errors unchanged. Set per source with `server_retry_delays` in `app/sites/`.
- The YouTube rule and 502/504 are covered by automated tests only; errors can't be forced on real YouTube.

### Server error tests
Server (stop the old one first; project root): `.\.venv\Scripts\python.exe scripts\flaky_server.py "$env:TEMP\vdtest"`
Fail: `Set-Content "$env:TEMP\vdtest\fail.txt" 503` (or 429). Recover: `Remove-Item "$env:TEMP\vdtest\fail.txt"`
- A: Video link, Direct, auto-retry on: Get details, fail 503, Download; new message and countdown (about 1-2 min); recover, Retry now; finishes.
- B: new name, same with 429: "limiting requests", no countdown, no new requests afterwards; recover, Cancel.
- C (optional): System proxy, Get details, stop the server, Download (VPN/proxy settings unchanged).

## Milestone 3 design (approved 2026-11-28)
- After Get details: "Download type" (video with audio, audio only, video without audio) and "Quality"
- Quality lists only what the video offers; hidden for audio only
- Default: video with audio, best quality up to 1080p (if all are higher, the lowest)
- Audio: original language preferred when the site identifies it (yt-dlp's ranking)
- No format conversion: audio keeps the source codec (e.g. `.m4a`, `.opus`). Rare codecs yt-dlp can't copy may become MP3
- Estimated download size, with separate video and audio added together; "unknown" if any part is unknown
- Short VPN hint with the IP caution on sign-in and network errors when using System proxy
- "Video without audio" is offered only when the source has a separate video stream without audio

Implementation: choices and estimate in `app/core/selection.py`; widget in `app/ui/widgets/format_options.py`.

Safety rules:
- Audio-only downloads are built in a staging folder inside `.incomplete`, then moved. From yt-dlp's source: with `--extract-audio`, an existing same-named video can be treated as the download, converted and deleted
- Partial files are kept separately for each link, type and quality

## Local merge test (nothing is sent to any website)
In the project root:

    New-Item -ItemType Directory -Force "$env:TEMP\vdtest"
    $ffmpeg = (Resolve-Path .\tools\ffmpeg.exe).Path
    Push-Location "$env:TEMP\vdtest"
    & $ffmpeg -y -f lavfi -i testsrc2=size=1280x720:rate=30 -f lavfi -i sine=frequency=440:sample_rate=48000 -t 20 -filter_complex "[0:v]split=2[a][b];[b]scale=640:360[c]" -map "[a]" -map "[c]" -map 1:a -c:v libx264 -pix_fmt yuv420p -b:v:0 1500k -b:v:1 500k -g 60 -c:a aac -b:a 128k -adaptation_sets "id=0,streams=v id=1,streams=a" -f dash manifest.mpd
    Pop-Location
    .\.venv\Scripts\python.exe -m http.server 8000 --bind 127.0.0.1 --directory "$env:TEMP\vdtest"

Leave that window open. In a second terminal, start the app: source "Video link", connection "Direct" (the link is on this PC, so nothing leaves it), link `http://127.0.0.1:8000/manifest.mpd`.

## Milestone 4 design (approved and built 2026-11-29)
1. Save one unfinished download (link, folder, name, type, quality, connection, chosen stream IDs and exact sizes when reported); no media addresses or cookies.
2. Partial files stay in the target folder's `.incomplete`, marked hidden in Windows. No single standard exists; staging on the same drive avoids a copy when finishing.
3. After reopening or a crash, show it paused with Resume and Cancel; no requests until Resume.
4. The connection can be changed manually while paused; fetch fresh details after a change; show the Direct warning.
5. Resume only with the same streams (and the same exact size, when reported). Otherwise say it can't be resumed and must start from the beginning (short, with "See more"), with Start again and Cancel. Keep partial data until the user chooses. yt-dlp's downloader code shows no ETag/If-Range check, and matching ID and size lowers the risk but doesn't prove the data is identical.
6. Optional auto-retry, off by default (switch on the Settings page), network/timeout only: after 15 s, 30 s, 1, 2 and 5 min, then stay paused. Countdown with "Retry now"; Pause/Cancel stop it. Existing short retries stay. No separate connectivity checks; never for sign-in, bot-check or rate-limit errors.
7. Short warnings with a "See more" / "See less" text link; the IP risk stays visible when collapsed. For both the Direct and auto-retry warnings.

Implementation:
- `app/core/retry.py` (countdown), `app/infra/pending.py` (saved download: `%LOCALAPPDATA%\VideoDownloader\pending.json`), `app/engine/hidden.py`, `app/ui/widgets/short_warning.py`
- yt-dlp reports chosen stream IDs and sizes before data arrives; resume reads the details again, checks them, then asks for exactly those IDs
- A new download deletes leftover partial files for the same link, type and quality
- A change of connection while paused discards old video details
- The countdown freezes while the Cancel question is open
- Windows connection messages and missing fragments after a lost connection now count as network errors

## Resume tests (local server first; see "Local merge test")
1. Settings: auto-retry is off; "See more" / "See less" works there and under Direct.
2. Turn auto-retry on. Video link, Direct, local link, Get details. Stop the server (Ctrl+C), then Download. A countdown should appear (allow about 2 minutes).
3. Press Pause (countdown stops) and Cancel then No (still paused). `.incomplete` is hidden in File Explorer.
4. Close the app, start the server, reopen: paused, Direct warning visible, connection can be changed (change and change back), and the server logs no request.
5. Resume: finishes and plays.
6. New name, same steps; during the countdown start the server and click "Retry now": finishes.
7. New name, stop at a paused state, then regenerate the video with one video quality (command below), start the server, Resume: "can't be resumed" with See more, Resume, Start again, Cancel. Start again finishes.
8. Larger permitted video over the internet (auto-retry off): Pause midway, close, reopen, Resume; it continues from the saved size and plays.

Command for test 7 (in `$env:TEMP\vdtest`, with `$ffmpeg` set as in the merge test):

    & $ffmpeg -y -f lavfi -i testsrc2=size=1280x720:rate=30 -f lavfi -i sine=frequency=440:sample_rate=48000 -t 20 -map 0:v -map 1:a -c:v libx264 -pix_fmt yuv420p -b:v 1500k -g 60 -c:a aac -b:a 128k -adaptation_sets "id=0,streams=v id=1,streams=a" -f dash manifest.mpd

## Milestone 5: Downloads page and queue design (all points approved 2026-11-30; 5A built, 5B and 5C to do)
Agreed as proposed: points 1-3, 6, 7 (two steps; navigation; list content except layout; saved data; existing-file check) and 8 ("New download" is always enabled from 5B). Point 5 agreed with Remove from list for missing files.

My layout request: a table with these columns:
- (no header) Cancel as an X icon; when finished, a bin icon that opens a popup: Remove from list or Delete file
- (no header) Pause/Resume icons; on error, a retry icon opening a popup with the message, Retry and Start again; when finished, a folder icon
- Name
- Status: progress bar (blue downloading, grey paused), Complete, Error, "Retrying in N s"
- Percent; when finished, an Open file icon
- Size: downloaded/total; when finished, file size
- Download speed (finished value: to decide)
- Time: remaining; when finished, finish date
- Type and quality move out of the table. "Clear history" sits next to "New download".

Suggestions (A-G, I, J, K approved; H approved with my request for warnings with next-step actions instead of a silent hold):
- A. Hover names and screen-reader names for icons; original simple icons. Popups for destructive actions default to Close.
- B. Status: also Starting, Combining/Saving, Waiting (5B), File not found, and the word Paused. Retry countdown text shown with the grey bar. Error text opens the same popup.
- C. No header for the percent column; Open file icon is a box with an outward arrow (not a triangle, which means Resume).
- D. Speed shows a dash unless downloading. Time shows a dash when paused or stopped by an error.
- E. Combined percent and size for separate video and audio (estimates marked "~"; if a total is unknown, show downloaded size only). Save progress so paused items show it after reopening.
- F. Clicking the name opens Details: type, quality, folder, link with Copy link, connection, last error. Connection can be changed there while paused or after an error, with the Direct warning. Resume/Retry hover text mentions the IP risk for Direct.
- G. Popups: error = Retry (keeps saved part), Start again (deletes it), Close. Countdown = Retry now, Stop retrying, Close. Finished = Remove from list, Delete file (Recycle Bin), Close; missing file = Remove from list, Close. Cancel and Clear history confirm.
- H (5B). Pausing an item lets the next one start (about 30 s later). A "Pause queue" button stops all. Resuming while another runs makes it Waiting, next in line. Network/server errors and countdowns hold the queue; errors specific to one video let the next start.
- I. Simultaneous downloads setting: not in M5; one at a time; a possible future option with no set milestone.
- J (5B). A 429, sign-in or bot-check error holds only that website's waiting items; other websites continue.
- K (5A, permanent). Stop yt-dlp at the first HTTP 429, for every website.

### Queue warnings (5B; approved)
1. A warning bar at the top of Downloads: short cause, recommended next step, "See more". It stays until resolved, also after reopening. Held items show "On hold". Retry now tries one item; if it succeeds, the queue continues. Nothing else changes the connection or contacts the site.
2. By cause:
   - Network or server error: holds the queue. Auto-retry countdown if on; otherwise wait. Retry now. Tip: wait a few minutes; check that VPN/proxy is as expected first (IP risk).
   - 429: holds that website. No auto-retry. Tip: wait at least an hour (cautious advice, no guarantee); shows time since the error; Retry now asks for confirmation within that hour.
   - Sign-in or bot check: holds that website. No auto-retry. Tip: repeated retries are unlikely to help; wait, or change connection in Details (IP risk).
   - Missing/broken tool or can't save files (disk, permission): holds the queue. Tip: fix first, then Retry now.
3. Errors for one video: show Error and continue. Two failures in a row from one website with unrecognised errors hold that website.

### Website badges (5A), search and filters (5C) (approved)
- Website icon before the name (5A), worked out from the link with no requests; name on hover. Original neutral badges (e.g. "YT", globe, course, series), not copies of logos and not downloaded from sites.
- Search by title or file name (5C, after the queue).
- Filters: website, status, type, file format (5C). Save these fields from 5A. "Clear history" still covers all finished entries and says so.

## Source and page design (approved)
Since 5A, source pages only cover the link and options stages (plus the file-name check); downloading, pausing and results happen on the Downloads page.
- "Source" dropdown at the top of Download: Video link, YouTube; more later (e.g. courses, series)
- Each source: `rules.py` (links and yt-dlp options, no UI) and its own `page.py` (layout and options). Register in `registry.py` and `pages.py`
- Shared: engine, session, `ui/download_flow.py` (stages, Pause/Resume, Cancel, dialogs) and `ui/widgets/`. A page may use its own widget instead
- Wrong source (on Get details or Enter): ask to switch; after No, show a floating tip pointing to the dropdown. No website requests. Works both ways. Yes moves the link but doesn't fetch
- "Remember Direct for YouTube": off by default, with warning; applied and announced when YouTube is selected; can be changed per download
- Stage 1: link, Get details, Advanced settings; Cancel only while getting details
- Stage 2: video details, folder, prefilled name, Download (Milestone 3 adds quality and type)
- Stage 3: Pause/Resume, Cancel, bar, percent, size/total (`~` = estimate), speed, ETA; fields and dropdown locked
- After success: saved path and "New download". After Cancel: stage 2
- Existing file: Rename or Overwrite. Overwrite downloads to a staging folder and replaces the old file only after success (no `--force-overwrites`)
- Each source keeps its own contents; last used source is remembered
- YouTube-only option `youtube:skip=hls` lives in the YouTube source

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
- Over HTTPS, a proxy's own 502-504 may be reported as a connection problem instead (not checked); it then follows the network retry rules.
- yt-dlp's own retries: after a lost connection or 502-504 on a split stream, it tried the video 6 times, then the audio 6 times (about 65-75 s in local tests). The app's rules don't control these. For 429, 5A stops yt-dlp at the first report.
- Only the dark theme exists; the theme setting (Light, follow Windows) is still to be built.

Fixed: the first `.gitignore` patterns (e.g. `downloads/`, `tools/`) also matched same-named folders inside `app`; they are now limited to the project root.
- Log redaction is a safety net: review logs before sharing (e.g. other sites may put tokens in URL paths).
- Error categories rely on yt-dlp's message wording, which can change.
- A link to both a video and a playlist currently reads only the video; the choice prompt comes in Milestone 6.
- YouTube bot check (2026-11-27). A verbose run reached YouTube and still got `LOGIN_REQUIRED`, with tools and Deno detected. Network reputation is a possible cause, not confirmed.
- Using account cookies with yt-dlp risks a temporary or permanent account ban. Never commit or share cookies or unreviewed verbose output.
- `youtube:skip=hls` hides HLS-only formats (e.g. some live streams).
- YouTube can offer many dubbed audio tracks (and DRC variants). The app relies on yt-dlp's ranking to pick the original (not yet checked on a real download).
- The size estimate imitates yt-dlp's choice, so it can differ from the real download. For streaming manifests it uses bitrate x duration, which can be too high.
- The local audio test doesn't exercise the same-name video deletion risk (`.m4a` vs `.mp4`); automated tests check that audio is staged.
- The best streams may use codecs (e.g. AV1) that some players can't play. Format choice is a future feature.
- Different types can produce the same file name; the app then asks to rename or overwrite.
- The early existing-file check can't predict every audio extension; then, or if the check fails, the file is detected during or after the download (audio is downloaded first). Renaming after that error isn't checked in advance.
- 429: the immediate stop covers the download itself. While details are being read (Get details, or the check before resuming), yt-dlp may still retry once.
- Don't run two copies of the app at once; nothing prevents it, and they share the same list.
- Recycle Bin behavior on USB or network drives isn't tested.
- Custom names replace `%` and `$` with `_`; folders containing them are rejected.
- Resume checks stream IDs, plus exact sizes only when the site reports them. Streaming manifests report none, so changed content with the same ID wouldn't be noticed.
- If yt-dlp can't use the checked details and reads the link again itself, sizes aren't rechecked (the same IDs are still required).
- If the app is force-closed or crashes, yt-dlp might keep running; end it in Task Manager before resuming (not tested).
- Each automatic retry includes the quick second attempt, so it can contact the site more than once.
- Automatic retries are not renewed until the user acts, even if some data was downloaded in between.
- The command-line tool still continues partial files without checking streams.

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
| 2026-11-28 | Future: opt-in automatic Direct for YouTube. The Cancel question does not pause the download (current behavior) |
| 2026-11-28 | Separate page code per source with shared download logic; "Source" dropdown; staged page |
| 2026-11-28 | Approved all 12 details; Cancel hides after details load; existing file offers Rename or safe Overwrite |
| 2026-11-28 | Direct warning also gives VPN advice and notes that without a VPN, System proxy may expose the real IP |
| 2026-11-28 | Approved the Milestone 3 design (all 7 points) |
| 2026-11-28 | Audio-only downloads use a staging folder to protect existing files; partial files separated by type and quality |
| 2026-11-28 | FFmpeg merging is tested with a locally generated stream |
| 2026-11-28 | When no size is given, estimate it from bitrate x duration; the Download page scrolls and wrapped text keeps its height |
| 2026-11-29 | Hidden partial-files folder; manual connection change while paused; resume only with matching streams; auto-retry times; "See more" warnings |
| 2026-11-29 | M5 becomes the Downloads page (home screen) and queue; playlists and later milestones move down one |
| 2026-11-29 | New downloads delete leftover partial files; countdown freezes during the Cancel question |
| 2026-11-29 | Milestone 4 passed testing; committed and pushed |
| 2026-11-30 | Server errors (502-504) get their own category; YouTube gets at most 2 retries for them (1 and 5 min), only with auto-retry on |
| 2026-11-30 | Server-error fix passed testing; committed and pushed |
| 2026-11-30 | Approved the Milestone 5 design: table layout, Details, popups, queue and warnings (5B), badges (5A), search and filters (5C), stop at first 429 |
| 2026-12-01 | Milestone 5A built |
| 2026-12-01 | Milestone 5A passed testing; committed and pushed |
| 2026-12-01 | Fix dropdown arrows globally now; sizes and speeds change units |
| 2026-12-01 | 5A fixes A-C passed and were pushed; Details warning fixed separately |
