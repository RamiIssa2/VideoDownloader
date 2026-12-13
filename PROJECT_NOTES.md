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
| 7 | Log viewer, settings, yt-dlp updates, UI polish, first-run guide and Help tab | Everything is usable from the app |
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
- [x] Details window warning fixed: 231 tests, the script and check D pass on my PC; other pages look right; committed and pushed
- [x] Milestone 5B: tests 1-11 and 258 tests pass on my PC (2026-12-02)
- [x] 5B fixes (fixes5b, 5c, 5d; see "5B fixes"): tested on my PC, 261 tests pass; committed and pushed (2026-12-02)
- [x] Milestone 5C (search and filters): tests 1-10 pass on my PC (270 tests); committed and pushed (2026-12-03)
- fixes5e (any same-named audio file triggers the name clash): REJECTED by me, never applied. Only the same final file name (same extension) should trigger a clash; solve it by controlling the audio format (MP3), see "Audio format plan".
- [x] fixes5f ("Start now" for downloads waiting out the 30 s gap): tested on my PC (273 tests pass); committed and pushed (2026-12-03)
- [x] Audio as MP3 (`audio_mp3.zip`): tests 1-8 pass on my PC (278 tests); committed and pushed (2026-12-03)
- Dropdown looks, first try (`looks1.zip`): filter panel passed (committed); single-choice lists failed: no hover colour, darker strips at the top and bottom of the list
- [x] Dropdown looks, second try (`looks2.zip`): tests 1-4 pass on my PC (278 tests); committed and pushed (2026-12-03)
- [x] Milestone 6 (playlists): done and pushed (steps 1-3, markers, groups, per-video options, scroll fixes), 324 tests, 2026-12-05.

Code: `app/main.py`; `app/ui/` (window, download area, shared page flow, `widgets/`, theme, job runner); `app/sites/` (`base.py`, `registry.py`, `pages.py`, `video_link/` and `youtube/`, each with `rules.py` and `page.py`); `app/core/`; `app/engine/`; `app/infra/`; `app/cli.py`; `tests/`.

Commands (from the project root, using `.\.venv\Scripts\python.exe`):
- App: `-m app.main`
- Video details: `-m app.cli info "<link>"` (add `--direct` to skip the system proxy)
- Download: `-m app.cli download "<link>" [--folder PATH] [--name NAME] [--type video|audio|video-only] [--max-quality P] [--direct]`
- Tests: `-m pytest` (install with `-m pip install -r requirements-dev.txt`; pytest 9.2.0)

Dependencies: `requirements.txt` = needed to run the app; `requirements-dev.txt` = that file plus development tools.

Logs: `logs\app.log`, 1 MB per file plus 5 backups.

## 8. Next steps
1. Milestones 1-6 and 7A (Logs page) are DONE and pushed (logs4, 344 tests, 2026-12-06).
2. 7B and 7A are DONE (settings4 pushed, 353 tests). Milestone 7 continues in this order: 7B Settings review (settings1 tested, check 3 failed; tested and pushed through settings4; 7B is done), 7C yt-dlp update + About page, 7E first-run guide + Help, 7D polish last.
3. Then 8 (packaging; must include `app/ui/assets/`), 9 (future).

Pending, not blocking: GitHub Support request to enable private repositories (not confirmed sent).

## 5B fixes (2026-12-02; tested and pushed)
Found in 5B testing:
1. A download that started after waiting showed no percentage (looping bar), and its total size rose with the downloaded size, then fell. Cause: a waiting download started without reading its details first, so no sizes were known (yt-dlp's own estimate was used). Now it reads its details first, like a new download (no extra request: yt-dlp no longer reads them again). `app/core/session.py`. Covered by a test that fails without the fix.
2. The rename message and the hold warnings no longer push the table down. They float over the top right of the Downloads page (`app/ui/widgets/floating.py`): messages fade after about 7 s (2 s fade); hold cards stay until solved, with Retry now and See more. All page messages (not only the rename one) now work this way.
3. Long names are cut with "..." only; a final "(1)" is no longer kept visible. (Numbering for clashing names stays.)
4. (fixes5c) Total size going up and down on the local test server: that server gives a fragmented (DASH) stream, and yt-dlp only guesses its size from the fragments seen so far, so the guess moves. Wikimedia (one plain file, exact size) never showed it. fixes5c kept a guess steady unless it differed by more than 15%, but a small local file still jumped. fixes5d (my suggestion, approved in spirit): while downloading, the total of each stream is the size from the video's details (never changed, only raised if the download passes it); an exact size from yt-dlp still wins; the 15% hold remains only for streams with no size in the details. YouTube downloads never jumped (details give a near-exact size); Wikimedia has an exact size and no "~" (expected). `app/core/combine.py`. Not a 5B regression (the same code ran in 5A; the local server used to finish instantly).
5. (fixes5c) The "(1)" suggested after "File already exists" now also avoids names used by queued/running downloads (it looked only at files on disk).
Not checked in Claude's environment (no real Qt): the floating position and size, the fade, the card's look.

## Milestone 5B (built 2026-12-02; tested 2026-12-02)
Checked in Claude's environment: 258 tests, and the window logic against a Qt stand-in. Not checked: how the real window looks (queue button, warning bars, the (i) button, underline on hover), timing with real downloads, and an existing `downloads.db` being upgraded.
What it does (all as approved):
- Several downloads can be added at any time. One runs; the rest show Waiting. Order: as added; Resume, Retry or Start again while another runs go next in line, in the order pressed. The table stays newest first.
- Gap: 30 s after a download from a website ends (finished, failed, paused or cancelled) before the next one from the same website starts automatically ("Waiting 24 s"). Another website starts at once. Resume with nothing running starts at once, and so does a download added when nothing waits.
- A waiting item reads its details again when its turn comes; one that starts at once reuses them.
- Pause on a waiting row takes it out of the queue (Paused); X cancels it. "Pause queue" / "Resume queue" button next to Clear history: pauses the running download, which goes back first in line. After reopening, waiting items stay waiting and the queue is paused.
- Holds (warning bar with See more, Retry now, time since the error; shown only while waiting items are affected; derived from the error rows, so the same after reopening): network, server, timeout, missing tool, can't-save errors hold the whole queue; 429 and sign-in/bot check hold that website; two unrecognised errors in a row from one website hold it. Errors about one video hold nothing. Held items show "On hold". Retry now resumes that one download (asks first for 429 within an hour, or from an earlier session).
- Duplicates (same link, type, quality, folder as an unfinished item): popup with Close and Resume existing / Show error / Show in list; it says if the connection differs and never applies the new choice. A new name used by another unfinished item in that folder: nothing added, a free "name (1)" filled in. Rename after an existing-file popup also offers a free "name (1)".
- A file with that name appearing after the item was added (no Overwrite): the old file is kept and the item restarts as "name (1)" (next free number), at the front of the queue; Details and the row's hover text say it was renamed.
- Name cell: badge, name, (i) Details button right after the name; long names cut with "..."; hover underlines the name with a hand cursor.
- Saved list: new columns `queue_pos` and `renamed_from` are added to an existing `downloads.db` automatically.
- Local test server: `--rate KB` slows downloads (`scripts/flaky_server.py`).
Files: `app/core/manager.py` (queue, holds, duplicates, numbering), `naming.py`, `messages.py` (hold texts), `table_view.py`, `formatting.py` (cutting names), `app/sites/info.py` (website name and key), `app/ui/widgets/name_cell.py`, `downloads_page.py`, `downloads_controller.py`, `main_window.py`, `download_flow.py`, `app/infra/history.py`, tests in `tests/test_queue.py`.

### 5B tests
Server (stop the old one first): `.\.venv\Scripts\python.exe scripts\flaky_server.py "$env:TEMP\vdtest" --rate 300` (the 20 s test video then takes about 20 s). Use Video link, Direct. Different links to the same file: `http://127.0.0.1:8000/manifest.mpd?a=1`, `?b=2`, `?c=3`. A different website: `http://localhost:8000/manifest.mpd`.
1. Queue: add "a", then "b" and "c" straight away. a runs; b and c say Waiting; New download stays enabled; Pause queue is visible.
2. Gap: when a finishes, b waits about 30 s ("Waiting N s"), then runs; c waits about 30 s after b.
3. Another website: add "a", "b", then "d" (localhost link). When a finishes, d starts at once; b follows after its gap.
4. Pause queue while one runs: it pauses and shows Waiting; nothing starts; Resume queue continues it first.
5. On a Waiting row: Pause makes it Paused; Resume while another runs makes it Waiting again; X removes it (after the popup).
6. Close with items waiting, reopen: still Waiting, Resume queue shown, nothing starts until pressed.
7. Duplicate: add the same link and options again while one is running/waiting (Show in list), paused (Resume existing), or failed (Show error). Switch the connection first to see the explanation.
8. Name clash: a waiting item named "x"; add another link named "x": nothing is added; "x (1)" is filled in.
9. File appears: with a running and "x" Waiting, copy any file named x.mp4 into the download folder. When x starts it becomes "x (1)", the message appears, your x.mp4 is untouched.
10. 429: a running, b waiting. `Set-Content "$env:TEMP\vdtest\fail.txt" 429`. a fails; a bar appears; b says On hold; Retry now asks; remove `fail.txt`, Retry now; a finishes, hold bar disappears, b follows.
11. Details: the (i) button is visible after each name and opens Details; hover underlines the name. A 100-letter name ending " (1)" is cut with "..." and keeps " (1)".

## 5A fixes (2026-12-01; verified and pushed)
1. All dropdowns: no visible box around the arrow. The style is global (`app/ui/theme.py`), so new dropdowns get it too. The arrow is now the app's own image in `app/ui/assets/` (4 PNG files, normal and disabled; fixed colors, so a light theme will need its own). Packaging (M8) must include this folder.
2. Details: space between the link field and Copy link.
3. Sizes and speeds use B, KiB, MiB or GiB as suitable.
4. `QWindowsWindow::setGeometry` warning (fixed and verified). The first fix (delaying the resize) didn't help. A temporary script run on my PC showed the hidden warning text reserving 16 px but needing 18 once shown, so the window's minimum height changed during the resize. Likely reason (inferred): it was measured before the theme font was applied. Fix: wrapped labels apply the theme before measuring (`app/ui/widgets/common.py`).
5. Logs: `yt-dlp finished` may show a path in `.incomplete` (before the move); `Download finished, file is at` shows the final path. The earlier path saved in the list was already the final one (from the code).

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

## Milestone 5: Downloads page and queue design (all points approved 2026-11-30; 5A and 5B done, 5C next)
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

### 5B details (2026-12-01; all approved)
These fill gaps in the approved design above. All approved (including 5D).
1. Order: waiting items start in the order they joined the queue. Resume, Retry or Start again while another runs puts the item next in line; several keep the order pressed. No manual reordering in 5B. The table stays newest first, so waiting items run from the bottom up.
2. Waiting row: X cancels; Pause takes it out of the queue (Paused until Resume).
3. Gap: about 30 s before the next item from the same website, after one finishes, fails, is paused or cancelled, with a countdown on the waiting row. A different website, or no recent download from it, starts at once. Fixed value, no skip button or setting.
4. Fresh details: an item that had to wait reads its details again when its turn comes; one that starts at once reuses them.
5. Duplicates and name clashes, both settled before an item joins the queue:
   - Same link, type and quality in the same folder as an unfinished item: popup "This download is already in the list", with Close (changes nothing) and a second button by the existing item's state. Paused: Resume existing (normal queue rules). Error: Show error (opens Retry / Start again). Downloading, waiting, retry countdown or on hold: Show in list (no change, no early request).
   - (5D) The existing item keeps its own connection and file name; the popup's buttons never apply the new choices. The popup says if they differ. If resuming or retrying the existing item would use Direct, it shows the IP warning. To use another connection, change it in the existing item's Details (while paused or after an error), then Resume or Retry.
   - Different download, same file name as an unfinished item in that folder: ask to rename before adding, with a free "name (1)" filled in.
6. A file with that name appears after the item was added, without Overwrite (my request): keep the old file and save the new one as "name (1)", then "(2)" and so on, skipping names used by files or unfinished items. The row and Details show the final name and why it changed. If you're asked at add time, the Rename / Overwrite choice stays.
7. Pause queue: pauses the current item and starts nothing; the button becomes Resume queue, which continues that item first. Individually paused items stay paused. While the queue is paused, a row's Resume runs only that item.
8. After reopening: nothing starts by itself. The queue is paused until Resume queue.
9. Held website (429, sign-in, bot check): new items for it can be added and show On hold. Get details for it asks for confirmation first.

### Making Details easy to find (2026-12-01; all approved)
My concern: it isn't clear that clicking the name opens Details. My idea: a guide that plays the first time the app opens, replayable from a Help tab (later milestone).
1. An always-visible (i) button, named "Details" on hover and for screen readers; clicking the name still works. My comment: it stays visible at the end of the file name, and long names are cut with "..." (placement on the left is taken by the website badge). Claude's suggestions, awaiting my approval:
   - 1A (approved). Put (i) right after the name. When the name is too long, it is cut with "..." and (i) stays at the cell's right edge. Hovering over a cut name shows it in full.
   - 1B (approved, then reversed 2026-12-02): a final number such as " (1)" is NOT kept visible; names are cut with "..." only.
2. (Approved) On hover, the name is underlined with a hand cursor.
3. (Approved) The guide and Help tab go in M7. It plays automatically the first time only, can be skipped and replayed from Help; the app stays clear without it.

### Website badges (5A), search and filters (5C) (approved)
- Website icon before the name (5A), worked out from the link with no requests; name on hover. Original neutral badges (e.g. "YT", globe, course, series), not copies of logos and not downloaded from sites.
- Search by title or file name (5C, after the queue).
- Filters: website, status, type, file format (5C). Save these fields from 5A. "Clear history" still covers all finished entries and says so.

### 5C design (approved 2026-12-03)
1. Search box above the table, filters as I type; looks in title, file name and website name; ignores case; local only (no requests).
2. "Filters" button opens a small panel: Website, Status, Type (video with audio / audio only / video without audio), File format; each lists only values that exist in the list. Several choices in a group let a row through if it matches any; every active group and the search must match.
3. "Clear" appears when anything is active; the Filters button shows how many filter groups are on.
4. Visibility:
   - 4A. Checkbox "Keep unfinished downloads visible" (on by default): running, waiting, paused, on hold and error rows stay in the list whatever the search and filters say.
   - 4B. A row that causes a queue warning (429, sign-in...) is always visible, even with the box off.
   - 4C. A finished download is judged by the filters like any finished row; if it doesn't match, it leaves the list and a fading message says "Finished: <name> (hidden by the current filters)".
   - 4D. "Showing 12 of 40" = 12 rows shown of 40 in the list; it appears only while something is hidden. If nothing matches: "No downloads match." with a button to clear.
5. Search and filters are not remembered when the app closes.
6. "Clear history" still removes all finished entries, including hidden ones, and the confirmation says how many.
7. Ctrl+F focuses the search box; Esc clears it.
Code: `app/core/filters.py` (rules, no UI), `app/ui/widgets/filter_bar.py` (search row and panel), `app/ui/downloads_page.py` (rows are hidden, not rebuilt). The floating warnings now sit below the search row.
Not checked in Claude's environment (no real Qt): the look and position of the panel, Ctrl+F, Esc, the real hiding of rows.

### 5C testing notes (2026-12-03)
- Test 8 (warning row): a failed row is hidden by a search when the box is off only if no waiting download is affected; once downloads wait on it, it stays (as designed).
- Audio only from Wikimedia: the site has no audio-only stream, so yt-dlp downloads the whole video file and extracts the audio, which is why the size shown is large and the final file small. Not a size bug. YouTube has real audio-only streams (opus), so it never happens there.
- Audio only, same name again: the name check could not always work out the audio file's extension, so an existing audio file was missed and the download was numbered "(1)" afterwards. My decision: only the same final file name (same extension) is a clash; make the extension predictable by choosing the audio format (MP3) instead of widening the check.
- The quality list offers every quality the site has (e.g. 4K); only the preselected default is "best up to 1080p".

### Audio format (approved 2026-12-03; built in audio_mp3.zip)
- Setting "Save audio-only downloads as MP3" (Settings page), on by default. On: every audio-only download is converted to MP3 with ffmpeg at the best variable bit rate (`--audio-quality 0`, about 245 kbps). Off: the site's own audio format is kept where the site has a real audio-only file (e.g. .opus from YouTube).
- Sites with no audio-only file (Wikimedia): always MP3, whatever the setting, because the extension can't be known in advance otherwise; the smallest video that has sound is downloaded (`--format ba/w`) and the sound is taken out of it. A short warning with "See more" shows under the type choice.
- Because the final name is then exactly `name.mp3`, the same-name check is exact: only a file with that same name and extension is a clash (my decision; a wider "any audio format" check was rejected).
- The choice is saved with each download (history column `audio_mp3`; old rows count as "no"), so a resumed download keeps it.
- Lossy: MP3 is a conversion; the size shown for such a site is the video file that is downloaded.
- Plan: this setting becomes the default of the per-download audio choice in 6F.

### Milestone 6 design (approved 2026-12-03)
Idea: a playlist becomes ordinary downloads in the queue, one per chosen video (so gap, holds, pause, resume, search and filters all work). One listing request reads the playlist (titles, lengths, ids only); each video's details are read only when its own turn comes, like a single video.
Settled:
1. A link with both a video and a playlist asks first ("This video only" / "Show the playlist"), before any request; a pure playlist link goes to the item list. YouTube only for now (other sites only if yt-dlp reports a playlist).
2. Item list: checkbox, number, title, length; Select all / none; "12 of 40 selected" counts the whole playlist; a fixed-height scrollable box (same size for short and long lists, does not stretch the page) with pages of 15 videos (Settings, Advanced: 5-50); e.g. 42 videos = 3 pages, the last with 12. Private/deleted videos greyed out and not tickable (kept as a precaution). A repeated video is shown as "Repeat of #5", unticked and not tickable.
3. Type: video with audio / audio only / video without audio; quality "best up to" from a fixed list (2160, 1440, 1080, 720, 480, 360), default 1080. If the cap is not available: the closest below; if all are above: the smallest; if the cap is above the best: the best (yt-dlp format sorting `res:N`). Details show the quality really used. MP3 setting applies to audio only.
4. Names: original video titles, editable per video; naming option "Original title" (default) or "01 - Original title" (number = position in the playlist). Subfolder named after the playlist (editable, made safe for Windows), created when the first video starts.
5. In the Downloads list: each playlist has a header row (arrow, name, "5 of 12 finished", small overall bar, "Cancel remaining"); its videos are normal rows below it, indented, collapsible; the header shows when at least one of its videos matches the search/filters. Details shows "Playlist: name, video 3 of 12". Search finds videos by playlist name.
6. Failures: private, deleted or age-restricted video -> error on its own row, the queue goes on. 429, sign-in demand or network problem stop the queue as today. Never cookies. Age-restricted videos need a sign-in; no workaround is built (message: "Age-restricted: YouTube asks for a sign-in, and this app doesn't use account cookies"). Possible later: an optional separate account, my decision with the risk explained.
7. Own private playlists: set them to Unlisted on YouTube (works without sign-in), set back to Private afterwards. Not supported with a clear message: YouTube Mix/radio (endless), private lists such as Watch later or Liked videos.
8. Gap: one setting "Wait between downloads from the same website" in advanced settings, default 30 s, range 10-120 s, warning below 30 s ("Short waits make a temporary block more likely"); applies to everything. Rough reference (from memory of yt-dlp notes, not verified): YouTube is reported to limit guests to about 300 videos per hour.
9. Big playlists: note above 30 ticked videos ("About N minutes in total because of the wait between downloads", using the gap setting); limit 200 per add.
10. A video already in the list (same link, type, folder) is skipped and a message says how many.
11. Test: local test playlist on the test server for most testing; plus my own Unlisted YouTube playlist of 3-5 short videos.
Build order: (1) playlist list, names, subfolder, gap setting, failure handling; (2) the collapsing header; (3) the "Read exact qualities and size" link.
A2 (approved, final: back to the original proposal, no batch "Read details" step): ticking a video shows its name box (step 1). Step 3 adds per-video type and "up to" quality and a link "Read exact qualities and size", which reads that one video's details only when clicked (real quality list and size); details read are reused at download if less than an hour old. The wait before reading is a setting in Settings, Advanced, on/off (my suggestion: on by default, about 5 s, with a warning when off; to confirm when step 3 is built). Numbering applies to the whole list only.
D2 (approved; continuing a playlist): an existing subfolder is reused ("Continuing in the existing folder"); each video gets a marker: Downloaded before (history, exact by link), Already in the list (cannot be ticked), File found (name match in the subfolder, any extension, hint only), New (playlist seen before and video not known); a "Select new videos only" button; marked videos unticked by default. If history is cleared only the file-name hint remains; if the playlist title changes the folder name changes (editable). Known imprecision: a video I skipped earlier in a playlist I have seen also shows "New".

### Milestone 6 step 1 tests (built 2026-12-03, `playlists1.zip`)
Built: playlist list screen (paged, fixed height, ticks, names, numbering option, subfolder), video/playlist question, unsupported lists message, one queue item per video, gap setting and page size in Settings, Advanced, Playlist line in Details, private/deleted/age-restricted/members-only as per-video errors, `scripts/flaky_server.py --playlist`.
Not verified by Claude (no real Qt or yt-dlp here): layout, fixed height, page buttons, real yt-dlp playlist output.

Result (2026-12-03): pytest 301 pass; checks D1-D10 and E1-E2 pass on my PC; step 1 committed and pushed. My notes and answers (all agreed):
1. Numbering shows as a grey prefix ("03 -") before each ticked video's name box, live when the option changes. List order in Downloads stays as built (video 1 on top, playlist order).
2. Scroll bars: thin, rounded, visible handle (all scroll bars); space on the right of pages and of the playlist box.
3. Dropdowns ignore the mouse wheel unless clicked (focus).
4. Markers refresh while typing the playlist folder (short pause) and when the folder changes; newly marked videos are unticked.
5. "Video without audio" gives Unsupported format on the local playlist test files because they are ordinary mp4 files with sound inside (the old DASH test had separate streams). Correct behaviour, not a bug: for that check use the DASH test (see "Local merge test").
`playlists2.zip` tested (303 pass): checks 1, 2, 5 pass. Check 3 FAILED (dropdowns still changed: the wheel itself gave them focus); fixed in `playlists3.zip` (one file, `choice.py`: StrongFocus). Check 4: "Already in the list" shows, but videos marked "Downloaded before" stayed ticked; Claude asked for the exact steps. `playlists3.zip` tested: check 3 passes; committed and pushed (2026-12-04). Check 4 findings: "Downloaded before" is looked up by link only (any folder), so it also shows in a new empty folder, and it takes priority over "File found". Marker rules (approved, built in `playlists4.zip`, tested and pushed): Downloaded before = same folder in history and the file still there; File found = file name match without history; Downloaded in another folder = quiet note, still ticked; Select all does not tick Downloaded before / File found videos; changing the folder name re-evaluates the ticks (my own ticks are kept).
Refinements (approved 2026-12-04, built in `playlists5.zip`, 309 tests, waiting for my tests): (a) File found uses the final name (numbered if chosen, edited name included) and refreshes when the naming option changes; (b) New = the video was not in the previous reading of that playlist (ids kept in `playlists.json` next to the settings: playlist and video ids only; first reading marks nothing); (c) a finished download whose file is gone counts for nothing, also for "Downloaded in another folder" (my files were deleted everywhere, so it showed wrongly).
`playlists5.zip` tested: all checks pass (numbering, File found with numbering, deleted files, New marker); committed and pushed (2026-12-04).

### Milestone 6 step 2 (built 2026-12-04, `playlists6.zip`, 314 tests; tested: 6 of 8 checks pass)
Downloads list: a header row for each playlist (arrow to fold/unfold, name, "5 of 12 finished" plus ", 1 failed" if any, small overall bar, "Cancel remaining" with a confirmation); its videos are indented below. A group = neighbouring downloads of the same playlist (adding the same playlist again later makes a second group). The header shows when at least one of its videos is shown by the search/filters; search also matches the playlist name. A folded group still shows a video that causes a queue warning. "Cancel remaining" cancels the unfinished videos (running one last) and removes them from the list; finished ones stay.
`playlists6.zip` tested (314 pass; 6 of 8 checks pass) and pushed. Findings, approved and built in `playlists7.zip` (315 tests, waiting for my tests): (1) a group = same playlist AND same folder; the header shows the folder name I typed; the same playlist in another folder is another group; search also matches the folder name; (2) the group is shown by a thin blue line on the left edge of its rows (header to last video) and a very light tint behind the videos (a stronger one on the header); the name indent was removed.
`playlists7.zip` tested (315 pass): checks 1, 3, 4, 5, 7 pass. Findings: after a new download was added (and after folding) the videos lost the blue line and tint, because a row built while the page is visible is styled too early (fixed in `playlists8.zip`: the cells now paint the tint and line themselves instead of using style sheet rules); adding more videos of a playlist to a folder whose earlier group is further down starts a new group at the top, while a second add right after joins it. Question sent: keep that (each add is a batch, newest on top) or merge all of a folder's videos into one group.
Decision: keep one group per batch of neighbouring downloads (agreed).
`playlists8.zip` tested (315 pass): the line and tint stay after new downloads and folding. Findings, built in `playlists9.zip` (315 tests, waiting for my tests): the tint now covers the whole row (painted behind the table's cells, so no gaps); the header's blue line is thicker (5 px) and a little lighter than the videos' line (3 px). `playlists9.zip` tested: all checks pass; committed and pushed. Fold memory (approved): which groups are folded is remembered after closing (`folded_groups` in the settings file), built in `playlists10.zip` (316 tests, waiting for my tests).
`playlists12.zip` tested (324 pass): checks 1-4 pass; the scroll bar stayed on the New download page (check 5 failed), so the pages are now in a plain layout where only the shown page counts, and each source starts at the top; fixes in `playlists13.zip` (324 tests, waiting for my tests): scroll fix, "More options" as a plain underlined muted text link (not blue; Read/Cancel links keep their look; Select all/none/new keep theirs), and the Quality dropdown is greyed when a video's details give no heights. Earlier: `playlists11.zip` tested: all checks pass (324 tests). My notes and findings, handled in `playlists12.zip` (324 tests, waiting for my tests): (a) the "Read exact qualities and size" link moved to the right end of the options line; (b) the local test playlist gives no qualities or size (yt-dlp's generic extractor reports a single unnamed file), so the line now says "This website gives no quality or size details for this video."; YouTube works; (c) the New download page kept a scroll bar and an old scroll position because a stacked page is as tall as its tallest page: pages not shown no longer count and the page opens at the top when idle. Question sent, waiting for my answer: "More options" looks like a button; proposal: the accent-coloured bold text link style of "See more" (no box), also for the Read/Cancel links. Not committed yet (`playlists11.zip` changes included in the next commit).
Step 3 (approved 2026-12-04: label "Quality" with items "Up to 1080p"..., the read link as a quiet text link in the More options line; built in `playlists11.zip`, 324 tests, waiting for my tests): each ticked row has a "More options" arrow (closed by default) with Type and Quality dropdowns ("Same as list" first) and the link "Read exact qualities and size" (reads that one video only; after reading, the Quality items are the real heights plus "Best available (NNNp)", and a line shows qualities and the estimated size; "Read again" afterwards). Reads go one at a time; with the wait setting on (Settings, Advanced; default on, 5 s) the first read after a quiet time starts at once and later ones wait 5 s after the previous read, with a "Reading in N s..." countdown and Cancel; with it off a warning shows. A video that can't be read (private, deleted, age-restricted, members-only) is unticked; a website or connection problem cancels the other waiting reads. Details read are kept in memory and used when that video's turn comes if under an hour old (no second request); forgotten when the app closes.
(Earlier plan notes follow.) Step 3 plan: answers 3-6 agree; 7 agree with the "More options" arrow on each ticked row (closed by default); 1 and 2 agreed with comments (label name, where the link goes), Claude's answers sent and waiting for my confirmation, nothing built yet. Plan: per-video type and "up to" quality (default "Same as list"), the link "Read exact qualities and size" (one request for that video only), an on/off setting for the short wait before reading, details reused at download if under an hour old (kept in memory only).

Steps (PowerShell, project root; every command is shown alone so it can be copied):
A. Make 7 small test videos: `New-Item -ItemType Directory -Force "$env:TEMP\vdplaylist"`, then `Push-Location "$env:TEMP\vdplaylist"`, then `$ffmpeg = (Resolve-Path C:\Dev\VideoDownloader\tools\ffmpeg.exe).Path`, then the loop `foreach ($n in 1..7) { & $ffmpeg -y -f lavfi -i "testsrc2=size=640x360:rate=25" -f lavfi -i "sine=frequency=$($n*100):sample_rate=44100" -t 6 -c:v libx264 -pix_fmt yuv420p -c:a aac "Test video $n.mp4" }`, then `Pop-Location`.
B. Terminal 1 (leave open): `.\.venv\Scripts\python.exe scripts\flaky_server.py "$env:TEMP\vdplaylist" --rate 300 --playlist`
C. Terminal 2: `.\.venv\Scripts\python.exe -m app.main`. Source "Video link", connection "Direct", link `http://127.0.0.1:8000/playlist.xml`, press the read button.
D. Checks: list appears in a fixed-height box with 7 videos; tick/untick, Select all/none, counter; name box when ticked; numbering option; subfolder name; "Add N videos"; Downloads list order and wait; Details "Playlist" line; same playlist again = skipped message; Settings > Advanced dropdowns (page size 5 gives 2 pages: 5 + 2).
E. Real YouTube (own Unlisted playlist of 3-5 short videos): a `watch?v=...&list=...` link shows the question; the playlist link shows the list; download two.

### Numbering suggestion note (2026-12-03)
The suggested "name (1)" skips a number when a file with that name exists in ANY format (e.g. "name (1).ogg" makes the suggestion "name (2)" for an mp3). The name-clash question itself only counts the same name and extension. Kept as it is for now; to be decided if it bothers me.

### Dropdown looks (2026-12-03, built in looks1.zip)
- Choice lists (the ones with one choice): the list and its items share one background; only the item under the mouse (or chosen with the keyboard) is highlighted.
  - Why the first try failed: Qt (Fusion) draws the lists as a menu over the box, which ignores the style sheet's item colours and adds darker strips (menu margins). Second try: the app style no longer asks for that menu style (`_ListStyle` in `app/ui/theme.py`, so the list opens below the box), and every list is a `Choice` (`app/ui/widgets/choice.py`) with a styled item delegate. New theme colour "hover".
  - Side effect to check: the list now opens below the box and not over it.
- Filters panel: every item shares the panel's background; the choices under each heading (Website, Status...) are indented a little so the headings stand out; "Keep unfinished downloads visible" is not indented.
- Not checked in Claude's environment (no real Qt): how it really looks.

### Output formats, milestone 6F (approved 2026-12-05, built in formats1.zip)
- A "Format" dropdown next to Type: single download (FormatOptions), playlist list (list-wide), and per video in More options ("Same as list", or "Default" when the video's type differs from the list's).
- Video types: Original / MP4 (most compatible: `-S vcodec:h264,res[:cap],acodec:aac`, merge + remux to mp4; on YouTube up to 1080p; size estimate follows H.264/AAC) / MKV (repackage only). No re-encoding.
- Audio only: Original / MP3 (best VBR, `--audio-quality 0`) / M4A / Opus (`--audio-quality 192`, repackaged when the source already has that codec, else re-encoded). A short note under the dropdown says where quality is lost.
- Rule for sources with no separate audio stream (Wikimedia): Original -> MP3 (the format can't be known in advance); an explicit MP3/M4A/Opus choice is honoured.
- Settings: "Audio format" (default MP3, migrated from the old MP3 checkbox) and "Video format" (default Original) are the starting values of the dropdowns.
- If a stream doesn't fit the container, that video fails with "This video can't be saved in that format. Choose Original (or MKV for video)." (ErrorKind.CANT_CONVERT); it never stops the queue or other playlist videos. Never switches format silently.
- Name check, "(1)" rule and same-name warning use the extension of the chosen format. Details popup shows the Format (old downloads: Original).
- Stored: `DownloadRequest.output` (history column `output_format`, pending.json `output`); old `audio_mp3` still read when `output` is missing. Code: `app/core/output.py`.
- Real ffmpeg/YouTube can't be verified by Claude's sandbox: my tests decide (one short YouTube video per format, plus the local test server for the failure case).
- formats1 results (2026-12-05): 331 tests pass on my PC; checks 1-5, 7-9 pass. Check 1: Audio format showed Original because the migration read my old MP3 checkbox (it had been turned off in an earlier test); I set MP3 by hand. Check 10 (can't-convert failure) not testable by me for now (needs an Ogg/Theora video; unit-tested only).
- formats1 committed and pushed (2026-12-06). Answers to the open points below: all agreed; built in `formats2.zip` (333 tests): playlist markers/duplicates are format-aware (same extension = clash, Original matches any; `video_status(url, folder, output)`, `name_in_use(folder, name, extension)`, `same_format`); playlist row: length right after the title, marker note under the title, options on two lines, no horizontal scroll bar. A same-name warning for playlist videos still appears when the video starts (then "(1)"), as in the queue design. Check 10 skipped (agreed). Waiting for my formats2 tests.
- formats2 results (2026-12-06): checks pass. Findings: options lines not aligned and read link needn't be at the right; marked as "Downloaded in another folder" for other formats (old records with unknown format matched everything); a ticked video that clashes starts at once and gets "(1)" with no Rename/Overwrite choice; details text should stay visible when options are closed and name the format. Built in `formats3.zip` (335 tests): grid alignment, read link beside Format, finished files compared by real extension, details line visible when collapsed and with the format. Open questions to me (waiting): (1) one Rename/Overwrite/Skip question before adding playlist videos that clash; (2) add 240p and 144p to the quality list. Not committed yet (formats2).
- formats4 tests all pass (8 checks), committed and pushed (2026-12-06). Note: with Rename, the "(1)" is added when the download starts, not when added (as designed).
- formats3 tests all pass, committed and pushed (2026-12-06). Both questions agreed and built in formats4: `clashing`/`resolve_clashes` in `playlist_view.py`, `PlaylistItem.overwrite`, dialog in the playlist panel; `QUALITIES` now ends 240, 144.
- (Answered, see above) Open after formats1: (a) playlist, same video again in the same format: pending row shows the name without extension and the file gets "(1)" once it starts; markers and numbering in playlists should be format-aware like the single download; (b) playlist row layout: length next to the title "Title (3:45)", marker note on its own line under the title, no horizontal scroll bar, options rearranged instead of smaller text. Not committed yet.
- My chat preference: commands as code blocks, one per block, in the full form `.\.venv\Scripts\python.exe -m pytest` (not `python -m pytest`).

### "Start now" (approved and built, fixes5f)
A download that only waits out the 30 s gap shows "Start now" in place of Pause. Hidden while another download runs, a hold applies or the queue is paused.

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
- YouTube bot check (2026-11-27). A verbose run reached YouTube and still got `LOGIN_REQUIRED`, with tools and Deno detected. Network reputation is a possible cause, not confirmed.
- Using account cookies with yt-dlp risks a temporary or permanent account ban. Never commit or share cookies or unreviewed verbose output.
- `youtube:skip=hls` hides HLS-only formats (e.g. some live streams).
- YouTube can offer many dubbed audio tracks (and DRC variants). The app relies on yt-dlp's ranking to pick the original (not yet checked on a real download).
- The size estimate imitates yt-dlp's choice, so it can differ from the real download. For streaming manifests it uses bitrate x duration, which can be too high.
- The local audio test doesn't exercise the same-name video deletion risk (`.m4a` vs `.mp4`); automated tests check that audio is staged.
- The best streams may use codecs (e.g. AV1) that some players can't play. Format choice is a future feature.
- Different types can produce the same file name. If the file appears after the download joined the queue, it is saved as "name (1)" (5B); at add time you are asked.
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
- 5B: if the file that appeared is the same video, there are two copies. The download starts again from the beginning under the new name (details are read once more).
- 5B: the website for the gap and holds is the link's host name (www. removed); YouTube links are one website. Two names for one site count as two.
- 5B: "next in line" order (Resume while busy) is kept in the saved queue order, but the difference from normal items is forgotten after reopening.
- 5B: a waiting download reads its details again when it starts (one more request), unlike one that starts at once.
- 5B: the add-time name clash check compares file names typed or filled in; it can't tell whether two links would otherwise produce the same name.
- 5B: a hold card is shown only while something waiting is affected; a failed download alone shows just its Error row.
- 5B: the floating warnings sit over the top right of the table, so they can cover its first rows while shown.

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
| 2026-12-01 | Details warning fixed and verified; approved 5B details 1-4 and 7-9 |
| 2026-12-01 | Approved the duplicate popup buttons and automatic "name (1)" numbering |
| 2026-12-01 | Approved 5D: a duplicate popup never applies the new connection or name; all 5B details agreed |
| 2026-12-01 | Approved the (i) Details button right after the name, and cutting long names while keeping a final number |
| 2026-12-02 | Milestone 5B built; tests 1-11 passed |
| 2026-12-03 | Approved the 5C design; 5C built and pushed |
| 2026-12-06 | formats2/3/4 tested and pushed (clash question, 240p/144p); 6F done |
| 2026-12-05 | 6F output formats answered (all agree) and built (formats1.zip, 331 tests) |
| 2026-12-03 | Milestone 6 design approved (A2 original proposal, pages of 15, D2); step 1 built (playlists1.zip) |
| 2026-12-03 | Dropdown lists fixed (looks2), tested and pushed; Milestone 6 design proposed |
| 2026-12-03 | Audio MP3 tested and pushed; dropdown looks built (looks1.zip) |
| 2026-12-03 | Start now built and pushed; audio MP3 setting built (audio_mp3.zip) |
| 2026-12-02 | Total size from the video's details is kept fixed while downloading (5d); 5B committed and pushed |
| 2026-12-02 | Warnings float over the page (messages fade, hold cards stay); long names are cut without keeping "(1)"; waiting downloads read details first |
| 2026-12-01 | Underline the name on hover; first-run guide and Help tab in M7 |


## Milestone 7 design (answers 2026-12-06)
- 7A Logs page (sidebar, bottom, above Settings): newest entry at the top, like the history list (my request). Buttons: Refresh, Copy all (copies oldest first, the usual order), Open logs folder; filter All / Warnings and errors. The log is already redacted when written (links cut to their id, Windows user name shown as ~); the page redacts again. No separate "Copy for sharing" needed.
- 7B Settings review: agreed (sections Downloads, Formats, Playlists, Connection, Advanced; Clear history; Reset all settings with confirmation; default folder button).
- 7C yt-dlp update: I asked for an automatic check as well, shown on a separate About page (bottom of the sidebar, with versions of the app, yt-dlp, ffmpeg, deno). The "Update" button appears only when an update was found. Details of the automatic check (default, how often, which connection) still to be agreed with Claude's proposal. Updating keeps the old version as a backup.
- 7E: the first-run guide is minimal; the Help page has the details and a button to play the guide again.
- 7D polish: mostly done while building; a short list from me first.
- 7C answers (2026-12-06): "Check for updates automatically" is OFF by default; when ticked a dropdown appears: Once a day (first app start that day) / Once a week / Once a month. When a check succeeds and an update exists: a floating message at the top that fades, plus a small blue dot on the About button in the sidebar. The Update button appears only when an update was found.
- 7A follow-up notes from me (logs1 tests): (1) warnings/errors show no date and time like infos (probably the extra lines of a multi-line message); (2) show logs as a table: date and time, type, message; (3) pages of 500 entries with Newer / Older buttons so any log can be seen (1500 was the maximum shown); (4) sort dropdown: by date or by type (Info < Warning < Error), each up or down; (5) filters as one checkbox per type, all ticked by default. Claude's proposal sent; waiting for my answers.
- 7A redesign answers (2026-12-06, all agreed) built in logs2: table (Date and time, Type, Message = first line; click a row to read the whole entry below); pages of 500 with Newer/Older (Previous/Next for type sorts); sort dropdown (Date ↓/↑, Type ↓/↑ by seriousness); tick boxes Info/Warning/Error (DEBUG counts as Info, CRITICAL as Error; the app logs no debug entries); buttons Refresh, Copy page, Copy all results (both oldest first), Open logs folder. Log files kept: 10 of 1 MB (was 6). Cause of "warnings without date": the extra lines of a multi-line yt-dlp message; now one row per entry.
- logs2 findings (2026-12-06): checks pass, but page change/sort/refresh/reopen freeze the app for 30 s or more; Types should be a dropdown like Filters in Downloads. Not committed (logs2). Fix in logs3: reading 40,000 test entries takes 0.1 s here, so the freeze was in filling the Qt table (auto-sized columns, word wrap, very long first lines, drawing per cell). Now fixed column widths, no word wrap, rows fixed height, first line cut at 300 characters, drawing paused while filling, no second redaction when reading (redacted when copying), files read again only if they changed (Refresh forces it). Timings are logged: "Logs page: N rows shown in X ms" (debug level, shown as Info) and "read N entries in X ms". Types dropdown: button "Types" / "Types (2 of 3)" with tick boxes.
- logs3 results (2026-12-06): all pass and fast (rows shown in 2-17 ms); committed and pushed. My notes: the dropdown should be named "Filters" (more filters will come), and the timing lines (logged as debug) should go. Done in logs4: button "Filters" / "Filters (1)" with a "Type" heading in its panel; the timing log lines are removed. My own old Debug lines in the log can be deleted by me.
- 7B (2026-12-06, built in settings1): the Settings page scrolls and has sections Downloads (download folder with Choose button, keep history), Formats, Playlists (videos per page, details wait), Connection and safety (auto retry, wait between downloads), Data (Clear history, Reset all settings; both ask first, Close cancels; files and unfinished downloads are never touched). Reset also unticks "Remember Direct for YouTube" and goes back to System proxy on the YouTube page (`settings_reset()`). `Settings.reset()` writes `{}`. The theme choice stays for 7D.
- settings1 results (2026-12-07): all pass except check 3: a folder chosen in Settings does not reach the download pages (the other way works), and the row is pointless anyway. My ideas (Claude's proposal sent, waiting for my answers): (1) Settings gets quick links (a narrow list of section names at the left; click = scroll there) instead of sub-pages for now; (2) recent folders: a dropdown of the last 5 used folders in the folder field of the download pages (with Choose...); (3) in Settings a default folder per source (YouTube, Video link ...): "Last used folder" (today's behaviour, default), a recent folder, or Choose...; (4) "Remember Direct for YouTube" moves from the YouTube page to Settings (Connection and safety). Not committed (settings1).
- 7B redesign answers (2026-12-07, all agreed) built in settings2: (1) Settings has quick links at the left (click = scroll to the section, current section highlighted); (2) the folder field of the download pages (single and playlist) is a dropdown of the last 5 used folders that still exist, with Browse; (3) Settings > Downloads > Default folder: one dropdown per source (Last used folder = default, a recent folder, Choose folder...); a download starts in its source's default folder; changing the folder inside one download affects only it; "last used" is kept per source and is set when a download or playlist is added; the old single "Download folder" row is gone; the download pages apply a changed start folder when they are shown again (`folder_key`), without taking away a folder picked for the video being prepared; (4) "Use the Direct connection for YouTube by default" moved from the YouTube page to Settings (Connection and safety), with a short warning; the YouTube page applies/undoes it when shown while idle. settings1 committed and pushed.
- settings2 results (2026-12-07, not committed yet): all pass. Notes and what Claude did in settings3: highlight of quick links only moved for the first two sections because the page was too short -> room added below the last section so every section can scroll to the top; the quick-link list now has its own background between the sidebar and the page; Choose folder gave two items (C:\a and C:/a) -> folders are always stored with one spelling; the dropdown was small -> the list is wide enough for the longest folder and the Settings dropdowns are wider; a default folder that dropped out of the 5 recent ones made 6 items -> never more than 5 shown (the chosen folder stays); reading a new video now starts from the source's default folder again (a folder picked for the previous video no longer stays). By design: recent folders = the last 5 folders used for downloads (a folder used in the download page is added at download start); a folder that fell out of the last 5 is no longer listed. Open question to me: the Default folder rows in a grid (done), one row per source from the registry (done, no edit needed when a source is added) versus one source dropdown plus one folder dropdown (not done; Claude advises to wait until there are more than about 5 sources).
- settings3 results (2026-12-07): all pass, committed and pushed; only the Data section still could not scroll to the top (the room below the last section was worked out from an estimate). settings4 works it out from the real layout and again whenever the content changes (a warning appears, the window is resized), so it can't break when Settings changes.
- 7C: design agreed 2026-12-07 (only yt-dlp is checked/updated, via yt-dlp's own `--update-to`; backup in `tools\backup`; ffmpeg/deno shown under See more; app self-update notice via GitHub releases is Milestone 8). about1 tested (found: restore/update buttons stale, dot position, 300 s timeout too short). Fixed in about2.zip (365 tests); 7C is DONE (about3 tested and pushed, 365 tests). 7E answers 2026-12-08: Help page (sections in app/ui/help_content.py: add a section for every new feature), first-run guide = 4 steps in a non-modal dialog bottom right with a 'Where:' line and the matching page opened behind it; shown once (`guide_seen`), Reset all settings does NOT show it again, only the Help page button 'Show the guide again'. help1 tested (Help page ok with notes; the guide was rejected). Guide redesign requested 2026-12-08: no popup window outside the app; comic-style speech bubbles pointing at things (like a product-tour screenshot); simulated pages to show features; sections with steps (e.g. 'Add a video': New download button, source + Get details, options, Download; then 'Download history' in detail; Settings/About/Logs only short). Section 1 pointers settled by the user (help6.zip): 1 ur, 2 ul, 3 up, 4 up, 5 up, 6 down, 7 dl; link step covers the whole link row. 7E DONE and tested (help12.zip, 368 tests; all four guide sections pass; only polish left: the question popup uses the real QMessageBox with a simple title bar, a real OS window can't be embedded, maybe closer to Windows in 7D). 7E committed and pushed. 7D (2026-12-08): indent fix for Help and Settings section content built as polish1.zip (INDENT=18 in settings_page.py); theme (Dark/Light/System) and extra settings ideas proposed, waiting for answers. Next: 7D polish (ask the user for a short list; theme choice), then Milestone 8 packaging. Section 1 and Section 2 PASSED (help9.zip, 368 tests). Sections 3 (Playlists, 6 steps; no per-marker tags: the marker text is already printed on each row) and 4 (Quick tour: real sidebar buttons, pointer 'left') built as help10.zip; help12.zip: popup has a title bar again, playlist steps 2 and 3 use a wide bubble (Step.width = 640), step 5 points at a ticked row (3rd video), layouts are activated before measuring; help11.zip: playlist step 1 points at a real-looking question popup (the real QMessageBox embedded in the stage, pointer 'up'), page scroll rules in DemoPages.reveal (start at top; show the whole target; for 'up' pointers scroll so the target is near the top; the video list always starts at its first video), step 3 markers pointer 'down'. The first-run guide runs all four sections; Skip section skips one. Panel gets `self.form` for the guide. Nothing of 7E is committed yet: commit after the whole guide is done. help9.zip: step 2 tags order reversed (up, down, up, down, up); 'Skip section' moved to the top-right of the bubble (quiet button). Section 2 fixes in help8.zip (tags alternate down/up and touch the edge of the bright area, step 3 area = waiting + paused rows with an 'up' main pointer, folder tag in step 5, step 6 'up', 'Skip section' button, bubble width 340). Section 2 'Your downloads' (7 steps, built as help7.zip, waiting for test results): small name tags (Mark in help_content.py, pointer 'down' = tag above its part), several bright areas per step, demo list now has 5 rows (running, waiting, paused, failed, finished). Next after it: section 3 Playlists, section 4 Quick tour. Rebuilt 2026-12-08 (help4.zip; help5.zip fixes: demo showed the Video link page because it is the first source - now last_source=youtube; link step points only at the link field + Get details; user prefers text-only reports, no screenshots, free plan): the guide now shows the REAL Downloads and New download page classes with demo data (app/ui/guide/demo.py: separate copies with temp settings, empty history, example records, New download in the after-Get-details state), dimmed window with a bright cut-out and blocked clicks (overlay.py), bubble pointers (bubble.py): corners ul/ur/dl/dr (default), up/down centred, up_left etc., left/right; each step names its pointer in help_content.py; the user will say where each should point. (Earlier idea, replaced: simulated look-alike pages.) Original agreement 2026-12-08: everything simulated (no real pages) inside an overlay in the main window, speech bubble with pointer, highlight frame; sections with steps; order: 1 Add a video (7 steps), 2 Your downloads (detail), 3 Playlists, 4 Quick tour (Settings, Logs, About, Help); build section 1 first (help3.zip: app/ui/guide/ bubble.py, mock.py, overlay.py; texts in help_content.py; simulated pages must be updated when real pages change). Help fixes (tested, pass) (scroll highlight like Settings, 'Video without audio' wording) are in help2.zip. about3 changes were: dot smaller, busy bar while checking/updating/restoring, toast at top centre with 'See it in the About page', newest known version kept after restore so Update + dot return at once; one backup kept = the version before the latest update, replaced on each update; Restore shown only when the backup is older than the current version; update timeout 15 min. Facts: tools are `tools\yt-dlp.exe`, `ffmpeg.exe`, `ffprobe.exe`, `deno.exe`; yt-dlp.exe can update itself (`--update-to`, checks hashes, keeps a .old copy).

- 7D polish2 (2026-12-09, built, waiting for test results): every page (Logs, Settings, Help, About) has a fixed title bar (`PageHeader` in app/ui/widgets/page_header.py) that stays visible while the page scrolls; Help's "Show the guide again" button sits at the right of its title bar. Section content is indented (INDENT=18) on all four pages (About now has scrolling sections "Video Downloader" and "yt-dlp"; Logs content is indented). Space between sections = SECTION_GAP 24, space between settings inside a section = BODY_SPACING 6 (both in page_header.py, helper `add_section`). 368 tests pass. Next: theme (Dark/Light/System + Text size) as its own package, then speed limit, after-queue action ("When all downloads finish" under Downloads), notification, detailed logs. Rule: update help_content.py and demo pages for every new feature.
- 7D polish2 results (2026-12-09): checks 1-7 passed. Bugs found and fixed in polish3.zip: (a) Help/Settings end gap was wrong because `_fit_tail` measured the last body with coordinates relative to its holder (now mapped to the scroll content); (b) guide section 1 step 2 printed "mapTo(): parent must be in parent hierarchy" (the source box is outside the stack; reveal() now skips such widgets); (c) the embedded popup (section 3 step 1) grabbed the keyboard focus, so arrows stopped and Esc closed the popup (the overlay now takes the focus back, via focusChanged); (d) guide start-up felt slower: cause not found by reading, timing lines "Guide: ..." are now written to the log (Info) to find it. Open idea: the "See more" text of a warning should look attached to its warning (suggested: a thin accent bar on the left + indent, details in muted colour); waiting for approval.
- 7D polish3 tested and pushed (2026-12-09): all checks passed. Guide start log: pages built in 650-1228 ms (first start slower), first step 8 ms; idea if it still feels slow: build the third demo DownloadArea lazily. polish4 (built): `ShortWarning` is now a small widget (short text + "See more" link; the details sit in a frame with a 3 px accent bar on the left, indent and muted colour); same API (set_text, set_expanded, expanded, linkActivated). Waiting for results. Next: theme package.
- 7D polish4 tested (2026-12-09): all checks pass; user wants the "See more" details in the same colour as the warning (yellow) instead of light grey, and the bar the same colour. polish5 (built): details text uses the warning's own object name; bar yellow for warnings, grey for plain ones (dialog texts). Not committed yet; waiting for polish5 result. Next: theme package.
- 7D polish5 tested (2026-12-09): pass; found (a) the About tools "See more" opened and closed at once the first time: the versions arrive again after showing the page and `set_text` collapsed it -> now the same text keeps the open/closed state; (b) details text looked a lighter yellow than the first line -> the details are now rich text like the first line (not verified by eye). polish6 built; commit after its result. Next: theme package.
- 7D polish6 tested (2026-12-09): pass. Correction: the user WANTS the "See more" details (text and bar) in a LIGHTER yellow than the first line (I had misread it). polish7: new colour `warning_soft` #f7d6a3 (theme key; the future Light theme needs its own value), `QLabel#warningSoft`. Plain (grey) messages unchanged. Commit after polish7 result. Next: theme package.
- 7D polish7 tested and pushed (2026-12-09). theme1 (built, waiting for results): Settings > Appearance (Theme Dark/Light/System, Text size Small/Normal/Large, 9/10/11 pt), applied at once, saved as `theme` and `text_size` in Settings (Reset puts Dark/Normal back and applies it). `app/ui/theme.py`: `DARK`, `LIGHT`, `COLORS` (the colours in use; code that paints itself reads `COLORS[...]` when it paints, never `DARK`), `notifier.changed` signal (icons clear their cache; Downloads page rebuilds its rows; Logs recolours; warnings redraw their link), `apply_theme(app, mode, size)` (callable at any time; System follows `styleHints().colorScheme()` and `colorSchemeChanged`). RULE: new colours go into BOTH palettes; widgets that fix a colour at construction must connect to `notifier.changed`. Help got an "Appearance" section; the Quick-tour Settings step mentions the theme. 370 tests (+3 in tests/test_theme.py; one needs PySide6). Text size Large may clip fixed-height rows: to check. Next: second settings package (speed limit, "When all downloads finish" under Downloads, notification on finish/fail, detailed logs).
- theme1 tested and pushed (2026-12-09): all pass. Notes: Light warning yellow too light (warning #7a4600, soft #a8690f in theme2); Large text: guide Playlists step 3 bubble overlapped its area (bubble too tall for the room above) -> the bubble width now grows with the text size (x1.25 for Large, capped to the window; `text_scale()` in theme.py). If another step still clips at Large, a fallback would be to flip the pointer side. theme2 built, waiting.
- theme2 tested (2026-12-09): Light warnings, Light details and Normal guide pass. Large-text findings fixed in theme3: bubble width grows x1.4 at Large (was 1.25, `1 + (scale-1)*4`); guide Section 2 step 2: the Details tag now points `down` (above its part) so it no longer hides behind the bubble at Large (also fine at Normal). Not committed yet (user waits for the final fixes).
- theme3 tested and pushed (2026-12-09): all pass; 7D theme part DONE. extras1.zip (built, waiting for results; 376 tests): Settings > Downloads: "Limit download speed" (No limit/250 KB/s/500 KB/s/1 MB/s/2 MB/s; `speed_limit` in Settings; `engine.rate_limit_kb` -> yt-dlp `--limit-rate NNNK`; applies to the next download), "When all downloads finish" (Do nothing/Close the app/Shut down the PC; NOT saved: `Settings.after_queue` is memory-only and goes back to Do nothing at every start, also on Reset; shutdown = `ShutdownDialog` 60 s countdown with Cancel, then `app/infra/power.py` `shutdown /s /t 0`), "Show a notification when downloads finish or fail" (`notify`, off by default; one Windows tray message per finished queue, only if the window is not active); Data: "Write detailed logs (for troubleshooting)" (`detailed_logs`, off; `set_detailed_logging` sets the file handler to INFO or DEBUG; debug lines = yt-dlp command lines and yt-dlp output lines, redacted like all logs). Queue-finished detection is Qt-free: `app/core/queue_watch.py` (`QueueWatcher`: nothing running, nothing queued, no retry coming, no paused download; reports finished/failed counts once). Help got "Speed, notifications and shutting down". RULE: update Help and guide texts for each new feature. Next: Milestone 8 (packaging) after the user's results; later: language, start with Windows.
- extras1 tested and pushed (2026-12-09): all 8 checks pass (speed limit stays under 250/500 KB/s on the local test server). 7D functionally done. Open design (waiting for the user's agree/Ok/don't agree, NOT built): (1) richer notification text; (2) "Debug" level in the Logs page filter; (3) Settings rows: label (+ note) left, control right, thin separator lines, hover highlight, content max width ~820 px; (4) sliders instead of dropdowns: download speed (steps + "No limit" at the end), playlist videos per page (5-50 step 5), wait between downloads (10-120 s step 10), live value label, wheel ignored unless focused, saved values snap to the nearest step.
- design answers (2026-12-09): all agreed. layout1.zip (built, waiting for results): Settings rows (`app/ui/widgets/setting_row.py`: `SettingRow` = name + grey note left, control right, faint line below `line`, hover highlight `row_hover`, content max width 820 (`MAX_WIDTH`), a click on a tick box's name toggles it); `StepSlider` (QSlider with ticks + live value text, wheel only when focused, unmoved saved values show at the nearest step): speed 300-900 KB/s step 100, 1-2 MB/s step 0.1, then "No limit" at the end (stored: 0 or 300-2000, old values snap on read); videos per page 5-50 step 5; wait between downloads 10-120 s step 10. Notification text: one download -> "Download finished/failed" + its title; several -> "Downloads finished" + "N finished, M failed. Open the app to see why." Logs: new "Debug" type (own filter tick, grey = muted colour; Info normal, Warning yellow, Error red); DEBUG no longer counts as Info. `QueueResult` now carries titles. New theme keys `line`, `row_hover` in both palettes (RULE: new colours in both palettes).
- layout1 tested (2026-12-09): pass with notes; layout2 (built, waiting): tick boxes now have a visible outline (grey 2 px border, accent fill + white tick `app/ui/assets/check.svg` when on; Milestone 8 packaging must include assets); no max width for Settings rows (`MAX_WIDTH = 0`); sliders styled by style sheet (visible round handle, accent filled part before it) and the step ticks are drawn by `_Slider.paintEvent` (style sheets remove Qt's own ticks); fixed the page jump in Settings when a warning shortens the page (Qt clamped the scroll position, the tail room was fixed one event later): `_settle_soon/_settle` keep the scroll value and pause drawing for that moment (Help has the same `_fit_tail` pattern, not changed because its content doesn't change by itself).
- layout2 tested (2026-12-09): pass with notes; layout3 (built, waiting): ticks drawn in device pixels (equal thickness on scaled screens); the page jump in Settings is now fixed WITHOUT pausing drawing (that caused a flicker): the room below the last section is fixed synchronously on the content's LayoutRequest (`_fit_tail_now`); tick box outline/fill style only in Settings rows (filters keep the old look); filter panels (Downloads and Logs) are placed by `app/ui/widgets/popup_place.py::show_under` (below the button, above it if there is no room, always inside the screen) - fixes the Downloads filter going off screen when maximized.
- layout3 tested (2026-12-09): checks 1,3,4,6,7 pass; check 2 FAIL (the Settings page jump came back with the synchronous fix; the pause-drawing fix of layout2 had no jump but a flicker); check 5: Downloads filter panel must open down-LEFT (right edges line up). layout4 (built, waiting): Downloads filter opens to the left (`show_under(..., to_left=True)`; Logs unchanged); the Settings scroll code writes debug lines "Settings scroll: ..." (value, range, tail, layout/resize events) to the log when detailed logs are on, to find the exact order of events behind the jump. TEMPORARY: remove the trace after the fix. Not committed yet (layout1-3 waiting).
- layout4 tested (2026-12-10): Downloads filter opens down-left: pass. The jump trace showed the scroll VALUE never changes (982 all the time); the content height goes 2057 -> 2031 -> 2035 within 30 ms (the room below was measured wrongly for one moment), so what is seen is a half-finished layout being drawn, not scrolling. layout5 (built, waiting): `SettingsPage._freeze/_thaw`: before a warning opens/closes (slider, tick box, See more: `ShortWarning.aboutToChange`) a picture of the page is put over the viewport (transparent to the mouse) and removed when the layout has been quiet for 80 ms; removed the trace and the synchronous tail fix. If this still flickers/jumps, next idea: stop using the tail room and scroll with a spacer sized once per resize.
- layout5 tested (2026-12-10): checks 1,2,3,5,6 pass; slight wobble left; check 4: handle lags at 30 s when dragged fast and the warning can look stuck (the 80 ms picture). layout6 (built, waiting): removed the picture trick AND the measured "tail" widget from Settings. The last section's title can reach the page top by extending the scroll range only (`_extend_range` on `rangeChanged`: max = last title's y; nothing is measured or resized, so the 4 px measuring error can't happen). Help still uses the tail (its content doesn't change by itself). If a jump/wobble remains, trace again.
- layout6 was NOT used (2026-12-10): the user disagrees with removing the tail widget and the measuring; he asked to DELAY the measuring instead. layout7 (built, waiting): tail back, no picture trick; `_fit_tail` runs from a 120 ms single-shot timer restarted by every layout/resize/show event, so it measures only when the layout is quiet. If a wobble remains: trace the sequence again (the earlier trace showed the value constant and the content height 2057 -> 2031 -> 2035).
- layout7 tested (2026-12-10): checks 1,4,5,6 pass; jump still there (2, 3). User's idea (adopted): measure the room below the last section only when it can change - at show, window resize, text size/theme change, after Reset - never on warning open/close (it depends only on the last section's height and the window height). layout8 (built, waiting): no content event filter any more; `_tail_timer` (120 ms) is started by showEvent, resizeEvent, `notifier.changed` and Reset. If a jump remains, it is not the tail: trace again (value constant in the earlier trace).
- layout8 tested (2026-12-10): jump unchanged, so it is NOT the tail measuring (the trace also showed the scroll value constant). New theory (layout9, built, waiting): while a warning closes, the content widget is still the old (taller) height for one event, and the root layout shares the extra height among rows/holders (Preferred policy), so rows spread then come back. Fix: `layout.addStretch(1)` after the tail in the Settings and Help root layouts, so the stretch takes extra height. The picture trick hiding the jump fits this theory. Tail measuring stays only at show/resize/theme/reset.
- layout9 tested (2026-12-10): the jump is gone for the slider/tick warnings; only "See less" still jumps. Theory for layout10 (built, waiting): for one moment the warning widget/row is taller than its new layout, and its label (default vertical alignment = centre) drifts to the middle of the extra height, then comes back. Fix: `addStretch(1)` at the end of the `ShortWarning` column and of the `SettingRow` column, and the labels inside are top-aligned. The tail measuring (show/resize/theme/reset only) and the root stretch stay. Next if still jumping: trace row positions.
- layout10 tested (2026-12-10): checks 2-5 pass; check 1: "See less" no longer jumps, but "See more" jumps from the SECOND time on (the first time after starting the app is fine). layout11 (built, waiting): experiment: the warning's link label takes focus by Tab only (`Qt.TabFocus`, a click no longer focuses it); plus a TEMPORARY trace of the Settings scroll value/range (log.debug "Settings scroll: ...") to see whether the scroll value moves at See more. Remove the trace after the fix. Note: WrapLabel (common.py) sets `minimumHeight` from `heightForWidth(self.width())` on setText/resize; a label that is hidden then shown can briefly carry a minimum for a stale width.
- layout11 tested (2026-12-10): still jumps; the trace was the key: at "See more" the scroll range grows in TWO steps (1459 -> 1481 -> 1571, ~27 ms apart, value constant), i.e. two layout rounds with a screen paint between them (first the frame appears with an empty text, then the wrapped text gets its height); "See less" shrinks in one step. layout12 (built, waiting): `flush_layouts()` (widgets/common.py: sendPostedEvents(LayoutRequest) up to 8 times) after every warning change (ShortWarning._render and SettingsPage._show_warning), so only the final layout is drawn; in `_render` the details text is set before the frame is shown; the scroll trace is removed (the link's TabFocus change stays). RULE: after a change that re-wraps text, call flush_layouts().
- layout12 tested and pushed (2026-12-10): all pass. MILESTONE 7D IS DONE (page titles, indents, spacing, theme + text size, speed limit, after-queue action, notification, detailed logs, Settings rows + sliders, Debug log type, filter panel placement, no page jumps). Lessons (for later pages): a page jump = a half-finished layout drawn between two layout rounds -> `flush_layouts()` after changes that re-wrap text; the Settings tail room is measured only at show/resize/theme/reset (`_tail_timer`); label text boxes inside rows are top-aligned with a stretch at the end. Next: Milestone 8 (packaging) - proposal sent to the user, waiting for answers (build tool PyInstaller onedir, portable zip first, tools folder beside the exe and writable, icon, version number, app-update notice from GitHub releases, third-party licenses if published). 377 tests.
- Milestone 8 answers (2026-12-11): user agrees with PyInstaller onedir, icon (tell where to swap a new logo), version 0.8 then 1.0, test as we go; wants a real INSTALLER (not only portable), wants the app to UPDATE ITSELF from GitHub Releases (no manual visit), wants to explore Releases; extras (language, start with Windows) go to "future features". Data found: settings.json + downloads.db live in %LOCALAPPDATA%\VideoDownloader (survive updates); logs and tools currently live beside the code (PROJECT_ROOT) and must move for an installed app; project /downloads/ folder = old test downloads, git-ignored, not packaged. Proposed design sent (waiting for agree): Inno Setup per-user installer, data/tools/logs in LOCALAPPDATA, self-update = check Releases API -> user clicks -> download setup over the chosen connection -> verify SHA-256 -> silent install + restart; staged in 3 packages (A: paths+icon+version+PyInstaller build script, B: installer, C: self-update), then first release.
- Milestone 8 round 3 (2026-12-11): user wants ONE normal release (no separate app-only/full files) because of slow internet, and asks what real publishers do about UAC/Program Files and tools folders. Answer sent: per-user install is the modern practice (no admin prompt; per-machine = UAC on every update unless a background service exists); updated files (yt-dlp, logs, settings) must live outside the replaced app folder. Proposed Velopack (vpk, needs .NET SDK on the build PC; PyInstaller onedir; GitHub Releases as update source; delta updates so only changed files download; has a Python library) instead of Inno Setup. Trade-offs to verify in a first test: fixed per-user install folder, uninstall "delete data?" question possible only via hook. Releases repo name = one constant in app/version.py (can be a separate public repo). Waiting for the user's choice (Velopack vs Inno Setup).
- Milestone 8 round 4 (2026-12-11): user chose INNO SETUP (custom install folder + uninstall question "delete settings and history?"), ONE full installer (with tools), tools stay in the APP folder (no data-folder tools; logs to LOCALAPPDATA yes). Design consequences sent: per-user install default (%LOCALAPPDATA%\Programs\..., writable, so yt-dlp self-update into tools works); Inno script must not overwrite an updated yt-dlp.exe with the bundled older one (onlyifdoesntexist / version check for tools; uninstall removes the tools folder); self-update downloads the whole setup (size to be measured; if too big later: installer without tools + first-run tool download). "All users / Program Files" option would break tools self-update (not writable) -> not offered now. Installer look: Inno modern wizard style + our icon/banner images. Waiting for the user's confirmation of these points, then Package A.
- Milestone 8 DECISIONS (2026-12-11, all agreed): Inno Setup installer, ONE full installer (with tools; maybe "installer without tools + first-run download" later if too big), per-user install (no admin prompt; install folder changeable; "all users/Program Files" NOT offered because tools self-update needs a writable folder), tools stay in the APP folder, logs go to %LOCALAPPDATA%\VideoDownloader\logs when installed, Inno modern wizard style + our icon/banner, uninstall asks "also delete settings and history?" (Keep default), the installer must not overwrite a newer yt-dlp.exe with the bundled older one, self-update downloads the setup from GitHub Releases (releases repo name = one constant, can become a separate public repo), only after the user's click, SHA-256 check, silent install + restart. Language option and Start with Windows -> future features. Packages: A (paths, icon, version 0.8, PyInstaller build script), B (Inno Setup installer), C (self-update), then first release.
- packA1 built (2026-12-11, waiting): app/infra/paths.py (FROZEN, APP_DIR, ASSETS_DIR, user_data_dir(), TOOLS_DIR beside the exe, LOGS_DIR in user data when frozen), settings uses user_data_dir, app icon (app/ui/assets/app.ico drawn by scripts/make_icon.py; app/ui/app_icon.py; window icon, taskbar id, tray icon), version "0.8", packaging/ (VideoDownloader.spec, launcher.py, README.md), scripts/build.ps1 (checks tools, pip installs pyinstaller into .venv, builds onedir, copies the 4 tools, checks qsvg.dll and images, -Zip switch). main.py: excepthook guarded when no console. Tests: tests/test_paths.py (5) -> 382 on the user's PC. To replace the logo: replace app/ui/assets/app.ico (see packaging/README.md).
- packA1 tested and pushed (2026-12-11): 382 tests pass; build works on Python 3.14.10 with PyInstaller 6.22.3 (no errors; took ~1 min); built exe passes all checks (icon in taskbar, About, tick boxes/arrows, download, logs in user data, Logs page). Dev run (python.exe): window icon yes, taskbar icon not the blue one (python.exe host; not chased). SIZES: dist folder 563 MB, of which tools = 467 MB, app = ~96 MB. User proposes: installer WITHOUT tools, tools downloaded on first run. Proposal sent (waiting): first-run tools download (yt-dlp, ffmpeg, ffprobe, deno), resume + checksum, connection choice, smaller ffmpeg build (essentials/shared), trimming unused Qt files; asked the user for file sizes. Nothing built yet.
- Sizes/sources research (2026-12-11): tools folder 467 MB (ffmpeg 165, ffprobe 164 static, deno 94, yt-dlp 23); app alone ~96 MB. BtbN "latest" release has ffmpeg-n9.1-latest-win64-lgpl-shared-9.1.zip (79 MB; also gpl-shared 88, master builds) + checksums.sha256; deno latest has deno-x86_64-pc-windows-msvc.zip (42 MB) + .zip.sha256sum; yt-dlp latest has yt-dlp.exe + SHA2-256SUMS (+ .sig). User agreed: tools NOT in the installer, downloaded on first run; ffmpeg shared LGPL first (test every format: mp4, mkv, mp3, m4a, opus; if one fails use GPL shared); links in ONE file; each download checked against the published checksum; connection choice = same two options as About (settings.update_direct).
- tools1 built (2026-12-11, waiting): app/infra/tool_sources.py (all links), app/infra/toolsetup.py (check_tools quick/deep, tools.json manifest with sizes+sha256, make_plan, download with resume + hash check, install by zip, get_tools; no Qt), app/ui/tools_worker.py, app/ui/tools_page.py (Get the tools / Repair the tools screen, stop/continue, progress), MainWindow root QStackedWidget shows the page when a tool is missing/damaged and starts services (auto update check, guide) only afterwards, About "Check the tools" (deep check -> repair screen or toast), Help section "The tools", build.ps1 -WithTools (default build has no tools), env var VIDEODOWNLOADER_TOOLS_DIR points the app at another tools folder (to test the first-start download). Start check = exists + size only (instant); deep hash only on request. A tools folder without tools.json (developer's) counts as fine. yt-dlp.exe only checked for presence (it self-updates). Tests: tests/test_toolsetup.py (16) + 1 path test -> 399 on the user's PC (398 + 1 skipped in the sandbox).
- tools1 tested (2026-12-11): 399 tests pass; Step 3 (normal start, Check the tools) pass; Step 4 (first-start download with VIDEODOWNLOADER_TOOLS_DIR): screen, download start and Stop/Continue pass, but "The deno checksum could not be found" (yt-dlp and ffmpeg got through). Cause unknown (format of deno's .zip.sha256sum not seen). tools2 (built, waiting): find_hash also accepts any layout that holds exactly ONE 64-hex hash; when a checksum text is not understood, the Logs page now records its first 160 characters (hash text only). If it still fails: ask the user to run `curl.exe -sL <deno sha256sum url>` and look at the text.
- tools2 tested (2026-12-11): 397 pass, 2 FAIL in tests/test_paths.py only because the user's terminal still had VIDEODOWNLOADER_TOOLS_DIR set (the tests did not clear it). tools3 (built, waiting): those two tests now remove the variable first. The deno/format checks (tools2 steps 3-5) are still to do. RULE: tests must not depend on environment variables of the tester's terminal.
- tools3 tested (2026-12-11): 399 tests pass; deno repair download OK (deno checksum fix worked); repair test OK; formats with the LGPL shared ffmpeg ALL PASS (mp4, mkv, mp3, m4a, opus); env var cleared. Tools feature DONE; user to commit/push tools1-3 together ("Download the tools on first start...").
- installer1 built (2026-12-11, waiting): packaging/VideoDownloader.iss (Inno Setup 6: per-user, no UAC, {autopf}\Video Downloader = %LOCALAPPDATA%\Programs, folder page kept, modern wizard style with our images in packaging/installer/*.bmp, desktop shortcut optional (unchecked), Start menu entry, launch after install, CloseApplications for updates, excludes tools\, uninstall deletes {app}\tools and ASKS "Also delete your settings, download history and logs?" default No, silent uninstall keeps data, AppId E06869A7-28EE-4F2A-8495-F770B8B9E45C = never change), scripts/make_installer.ps1 (finds ISCC.exe, writes dist\installer\VideoDownloader-Setup-<ver>.exe + .sha256), spec trims unused Qt files (opengl32sw, d3dcompiler, qpdf, Qt6Quick/Qml/Pdf/VirtualKeyboard, translations; if the built app fails to start empty DROP_* lists). Silent install for the future self-update: /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS.
- installer1 tested (2026-12-11): ALL PASS. Inno Setup 6.7.3 installed with winget. Build without tools = 74 MB folder; installer = 23 MB (was 563 MB with tools); no UAC prompt, no SmartScreen notice on the user's PC; wizard OK; first-run tools download OK from the installed app; uninstall question OK (No keeps data, reinstall keeps settings, Yes deletes). Trimmed Qt files: app works. User asked: should ffmpeg/deno be checked for updates like yt-dlp? Answer sent: not needed now (yt-dlp changes with websites; ffmpeg/deno rarely) - propose a future manual "update ffmpeg/deno" button (Repair flow re-downloads); user to decide. NEXT: Package C self-update. Plan sent: first self-update-capable release must be installed by hand, so first public release = 0.9 (with Package C), then test the update with a tiny 0.9.1; 1.0 later.
- Answers (2026-12-12): user agrees: Package C = version 0.9, first public release = 0.9, a tiny 0.9.1 to test the self-update; releases repo RamiIssa2/VideoDownloader in ONE constant (RELEASES_REPO in app/version.py); About blue dot also for the app update; manual "Update ffmpeg and deno" button -> FUTURE FEATURES (not now).
- update1 built (2026-12-12, waiting): APP_VERSION 0.9, RELEASES_REPO; app/infra/appupdate.py (fetch_latest_release from GitHub API releases/latest: needs assets VideoDownloader-Setup-<ver>.exe + .exe.sha256 on https://github.com/<repo>/releases/download/ only; download_setup via toolsetup.download with resume + sha256, reuses a good existing file; cleanup_old; start_installer: /SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LAUNCH=1 detached), app/ui/app_update_worker.py, About page: "Check for app updates", "Download and install X" -> progress + Stop -> "Install and restart" (only in the installed app; disabled in dev; waits while downloads run), status text, badge also for the app update, automatic check (same setting/gap/connection) also checks the app, MainWindow._install_update starts the installer then closes; Settings.known_app_update; Inno [Run] entry relaunches the app only with /LAUNCH=1; Help section "Updating the app"; packaging/RELEASING.md (GitHub Releases steps). Downloaded installers live in %LOCALAPPDATA%\VideoDownloader\updates. Tests: tests/test_appupdate.py (13) -> 411 on the user's PC (410 + 1 skipped in the sandbox).
- update1 tested (2026-12-12): 411 tests pass; About version 0.9 + button OK; "No release has been published yet." shown before the release; user built 0.9, installed it and published the first GitHub release v0.9 (steps 5-6 "done"). Note: app-update check had no moving bar (yt-dlp check has one) -> update2 (built): moving bar while checking. NEXT: 0.9.1 test release to prove the self-update (bump APP_VERSION to 0.9.1 with a tiny visible change, build, make installer, publish v0.9.1, then in the installed 0.9 click Check -> Download and install -> Install and restart).
- update2 tested (2026-12-12): 411 tests pass; SELF-UPDATE WORKS END TO END: installed 0.9 found v0.9.1 on GitHub, downloaded (progress, Stop), checksum OK, Install and restart closed the app, silent installer ran, the app restarted as 0.9.1 with settings/history kept, then "up to date". When a downloads is running the Install button is DISABLED with a tooltip (by design). MILESTONE 8 (packaging, installer, self-update) IS DONE; releases v0.9 and v0.9.1 published; version now 0.9.1.
- NEW STANDING RULE (user, 2026-12-12): with every release give RELEASE NOTES to paste on the GitHub release page: clear, short, meaningful (what the person gets, not code details).
- Possible next steps (proposal sent, waiting): (a) test on a clean PC / Windows Sandbox without Python; (b) THIRD-PARTY-NOTICES.txt + project LICENSE + repo README (PySide6/Qt LGPL is bundled; yt-dlp Unlicense; ffmpeg LGPL and deno MIT are downloaded, not bundled); (c) show the release notes in About when an update is available; future features: language option, Start with Windows, manual "Update ffmpeg and deno" button.
- Answers (2026-12-12): user agrees with next steps: (1) clean-PC test via Windows Sandbox (user has Windows 11 Pro), (2) license papers: wants a license for their code (choice + copyright name pending), (3) release notes in About (asked: what if notes are long -> proposal: plain-text box with a fixed max height, scrolls inside, "See more"-style, never renders links/markdown), (4) future features list. Sandbox steps + license options sent; waiting for the license choice, the name for the copyright line and agreement on the notes box.
- Sandbox test (2026-12-12): Windows Sandbox enabled; installer step PASS (no admin prompt, installs). Sandbox has NO internet (user uses a VPN on the host; likely full-tunnel/kill-switch vs the Hyper-V NAT). Plan sent: (1) diagnostics inside the Sandbox (ipconfig, Test-NetConnection, Resolve-DnsName), (2) meanwhile prove "runs without Python" by copying the tools folder (C:\Dev\tools-test) into the installed app's tools folder inside the Sandbox. Do NOT advise turning the VPN off casually (standing rule); only mention it as the user's own choice. Still waiting for: license choice, name for the copyright line, agreement on the release-notes box.
- Sandbox (2026-12-12): diagnostics showed the Sandbox network WORKS (IP 172.27.x, TCP 1.1.1.1:443 ok, DNS ok) - the earlier "no internet" was probably temporary; the copy-tools test PASSED (opens without Get-the-tools, About shows 3 tool versions, Check the tools OK, update check fails as expected without internet) = the installed app runs on a PC without Python. Optional later: retry the real tools download in the Sandbox.
- Decisions (2026-12-12): license MIT, copyright "Rami Issa" (2026; one line in LICENSE to change), release-notes box agreed (plain text, max height 110 px, scrolls inside, 3000 characters kept).
- legal1 built (waiting): LICENSE, THIRD-PARTY-NOTICES.txt (bundled: Python, PySide6/Qt LGPL, PyInstaller bootloader, OpenSSL, SQLite; downloaded: yt-dlp, ffmpeg LGPL build, deno), README.md (repo root; no personal details), build.ps1 step 4b copies LICENSE, notices and PySide6/shiboken6 license files from .venv dist-info into dist\VideoDownloader\licenses, appupdate.Release.notes (release body, plain text, shortened), About notes box above the install button (visible only when an update is pending and the release has notes), Help text. 412 tests on the user's PC. Plan: version 0.9.2, release v0.9.2 with notes; test the notes box with a temporary APP_VERSION "0.9.1" in the dev run then `git checkout -- app/version.py`; then self-update 0.9.1 -> 0.9.2.
- RELEASE NOTES for v0.9.2 (to paste): "- Added the MIT license and a third-party notices file (included in the installer). - When an update is available, About now shows the release notes above the Download and install button."
- legal1 tested (2026-12-12): 412 tests pass; licenses folder copied (only the Qt "LicenseRef-Qt-Commercial.txt" files were found in dist-info: the LGPL text is NOT in those packages - THIRD-PARTY-NOTICES links gnu.org; consider adding the LGPL-3.0 text file to the repo later); notes box OK (sits under the two buttons and status). User changed the spelling "licence" -> "license" everywhere (US spelling is the standard from now on).
- BUG FOUND (my mistake): the user ran build.ps1 BEFORE changing APP_VERSION to 0.9.2, then make_installer.ps1 named the installer 0.9.2 but it contained a 0.9.1 build -> installed "0.9.2" still said 0.9.1 and kept offering the update. Fix (fixver1, built): make_installer.ps1 refuses a build whose exe FileVersion differs from app\version.py; RELEASING.md says build after changing the version. PLAN: skip 0.9.2 -> version 0.9.3 (APP_VERSION in the zip), delete the bad release v0.9.2 on GitHub, publish v0.9.3; the installed (mislabelled) app has the notes box so it shows the notes before updating.
- Taskbar icon sometimes missing (user report, intermittent, even in the installed app): best-guess changes in fixver1: MainWindow.setWindowIcon + Inno shortcuts carry AppUserModelID "VideoDownloader.App" (same as app\main.py). Asked the user WHEN it happens (after update restart? Start menu vs desktop? title-bar icon?). Not yet in release notes until confirmed.
- RELEASE NOTES for v0.9.3 (to paste): "- Added the MIT license and a third-party notices file (included in the installer). - When an update is available, About now shows the release notes above the Download and install button."
- fixver1 tested (2026-12-13): 412 tests pass; committed; built 0.9.3; deleted bad v0.9.2; published v0.9.3; installed (mislabelled) app showed the notes box, updated to 0.9.3 and "up to date" - ALL PASS. Taskbar logo: used to go missing after the update restart, now fine (the AppUserModelID/window-icon change probably fixed it; keep watching; may now go into release notes as "taskbar icon more reliable" once confirmed again).
- licenses1 built (waiting): repo folder licenses/ with LGPL-3.0, GPL-3.0 and Apache-2.0 full texts (verbatim from Debian common-licenses); build.ps1 copies them into dist\VideoDownloader\licenses; THIRD-PARTY-NOTICES updated. PySide6's own dist-info only had the Qt commercial placeholder. Goes out with the next release.
- FUTURE FEATURES (agreed): language option; "Start with Windows"; manual "Update ffmpeg and deno" button; delta updates only if the 23 MB update ever feels too big; installer without admin is already done.
- licenses1 tested and pushed (2026-12-13): LGPL/GPL/Apache texts in the build pass.
- ROADMAP (user, 2026-12-13): next version = PARALLEL DOWNLOADS (setting: slider 1..3 or 5, step 1, "default on"); then Start with Windows + manual "Update ffmpeg and deno" button; finally the Language option (Arabic first) = version 1.0. Proposed numbering: 0.10 parallel, 0.11 Start with Windows + tools update, 1.0 language. Code facts for parallel: manager.py has ~28 uses of the single active_id/activity/speed/eta/_pausing_for_queue; DownloadsController has ONE JobRunner and untagged progress/status callbacks; other users: core/filters.py, groups.py (cancel_order), table_view.py, queue_watch.py, downloads_page.py (4), guide/demo.py (fake active download), tests (queue/list/queue_watch/filters). Gap rule (GAP_SECONDS, per website, measured from the end of the last download) conflicts with parallel starts. Design proposal sent with 7 numbered questions (default value, same-site rule A stagger by gap / B same-site serial / C none, speed limit per download vs total, errors/holds, UI per-row, slider semantics, numbering). Nothing built yet; waiting for agree/Ok/don't agree.
- PARALLEL DOWNLOADS (0.10), built as parallel1.zip (2026-12-13, waiting for results; 421 tests in the sandbox). User answers: slider 1-3 default 1; no wait between parallel starts (option C) but keep the wait setting (user finds 30 s too long: new default/minimum/warning STILL TO ASK); speed limit applies to EACH download; Pause queue pauses all; total speed bottom-right of the Downloads page (meaning "sum of the running speeds" - confirm). Design: `DownloadManager.running: dict[id, RunState(activity, speed, eta)]`, `MAX_PARALLEL=3`, `has_slot()`, `running_ids`, `is_running(id)`, `total_speed`, compat `active_id` (oldest running); jobs are `TaggedJob` with `.record_id`; `on_progress/on_status/finish(…, record_id=)`; `close()` accepts one Outcome, a dict or None. Controller: one thread per download, id-tagged signals, `start_next()` fills all free places. Setting `parallel_downloads` (1..3); Settings slider "Downloads at the same time"; speed note says "each download"; Downloads page label "N running · X/s in total" (only with 2+ running); Help section "Several downloads at once". Version 0.10. Next: 0.11 Start with Windows + manual "Update ffmpeg and deno" button; 1.0 Language (Arabic first).
- parallel1 tested (2026-12-13): 422 tests pass on the PC; checks 1-5, 7-10 pass; v0.10 committed, pushed and RELEASED. Check 6 FAILED: after Pause queue with 2 downloads running, the paused rows showed "Waiting 30 s" and after waiting 30 s and Resume queue they stayed waiting (cannot reproduce in tests; by design a stopped download rests the site for the wait setting; asked the user for the exact steps/log). User wants: total speed label also with ONE running download; wait setting default 10 s, slider Off (0) to 55 s in steps of 5, warning below 10 s (old saved values above 55 become 55); release notes always in a code block; user asked if build.ps1/make_installer.ps1 can be double-clicked (answer: no, run from PowerShell). parallel2 (0.10.1, built): label for 1+ running, new wait setting, resume_queue logs a line "Queue resumed: N waiting, N running, N places". Next after results: 0.11 Start with Windows + manual "Update ffmpeg and deno" button; 1.0 Language (Arabic first).
- parallel2 tested (2026-12-13): 423 tests pass; checks 1-4 pass; v0.10.1 released. Pause queue behaviour clarified by the user: with Pause queue, ALL waiting rows must say "Paused" (not "Waiting N s"), resuming the queue must NOT apply the site wait, and rows can be resumed one by one (the earlier "stuck waiting" was only the gap text). parallel3 (0.10.2, built): rows of a paused queue show Paused with a Resume button (manager.resume accepts a queued row while the queue is paused); downloads stopped by Pause queue skip the gap (`_no_gap`) and are first in line.
