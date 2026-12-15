"""The texts of the Help page and the first-run guide.

To document a new feature, add a section to HELP or a step to GUIDE. Keep the
texts short and only describe what the app does today.
"""

from dataclasses import dataclass

# Where a guide bubble's pointer is (see app/ui/guide/bubble.py).
CORNERS = ("ul", "ur", "dl", "dr")
EDGES = ("up", "down", "left", "right",
         "up_left", "up_right", "down_left", "down_right")
KINDS = CORNERS + EDGES

# (title, text). A blank line in the text starts a new paragraph.
HELP = [
    ("Download a video",
     "Open Downloads and click New download. Choose the source: YouTube, or "
     "Video link for other websites. Paste the address and click Get details. "
     "The app reads the title and the qualities that are available.\n\n"
     "Then choose Video with audio, Video without audio or Audio only, the quality, the "
     "format, the folder (Save to) and, if you like, a file name. Click "
     "Download. The video joins the queue on the Downloads page."),
    ("Playlists",
     "Paste a playlist link. The app asks whether you want this video only or "
     "the playlist. A playlist shows its videos in a list where you choose "
     "which to download, and the quality and format for the whole list or "
     "for single videos.\n\n"
     "Markers show a video that is already in the list, already downloaded, "
     "downloaded in another folder or new. Videos are read slowly, one at a "
     "time, to be gentle with the website."),
    ("Formats and quality",
     "Original keeps the file as the website provides it. MP4 and MKV are for "
     "video; MP3, M4A and Opus are for audio. MP4 prefers H.264 video and AAC "
     "audio, which play almost everywhere.\n\n"
     "If a video can't be saved in the chosen format, the app says so. Choose "
     "Original (or MKV for video) then. Your usual formats can be set in "
     "Settings."),
    ("Connection and safety",
     "System proxy follows your computer's settings, including a VPN or proxy "
     "you use. Direct skips them, so the website sees your own IP address. "
     "The app never switches between them by itself.\n\n"
     "The app uses no cookies and no accounts, so it can't download private "
     "or age-restricted videos. It doesn't bypass protection.\n\n"
     "If a website blocks or limits you, the download stops and shows the "
     "reason. Nothing is retried automatically unless you turned automatic "
     "retry on in Settings."),
    ("Updating yt-dlp",
     "Websites change often, and yt-dlp (the tool that does the downloading) "
     "needs updates to keep up. Open About and click Check for updates. If a "
     "newer version exists, an Update button appears.\n\n"
     "The old version is kept as a backup, and Restore version puts it back. "
     "An automatic check can be turned on in Settings, in the Updates section; it is off at first. "
     "Updates can't run while a download is running."),
    ("Updating the app",
     "In About, Check for app updates looks at the newest release on the "
     "project's GitHub page. If there is a newer version, a button Download "
     "and install appears (and a blue dot on About), with the release notes "
     "above it when the release has some. Nothing is downloaded or "
     "installed without your click. The downloaded installer is checked "
     "against the checksum published with the release; then Install and "
     "restart closes the app, installs and starts it again. It never installs "
     "while a download is running. Your settings and history stay.\n\n"
     "With the automatic check switched on (Settings, Updates), this check "
     "happens together with the yt-dlp check. The connection choice for "
     "updates is at the bottom right of About; Direct shows your own IP "
     "address to GitHub, and its warning has a See more link.\n\n"
     "The installer is not digitally signed (that costs money), so Windows "
     "may show an unknown publisher notice if you run it by hand."),
    ("The tools (yt-dlp, ffmpeg, deno)",
     "The app needs three free tools. They are not part of the installer: on "
     "the first start the app shows a Get the tools screen and downloads them "
     "once, from their official pages on GitHub, and checks each file against "
     "the checksum published with it. A stopped download continues where it "
     "stopped. The connection choice on that screen works like the one in "
     "About.\n\n"
     "At every start the app only checks that the files are there and have "
     "their size, which is instant. If one is missing or cut off (an antivirus "
     "program may remove files), the screen comes back as Repair the tools and "
     "downloads only what is needed. In About, Check the tools reads every file "
     "and compares it with what was installed, then looks up the newest ffmpeg "
     "and deno (two small requests to GitHub; yt-dlp has its own update "
     "buttons).\n\n"
     "If a newer version exists, or one is too old for this app, an Update "
     "tools button appears. It downloads only those tools, checks them, and "
     "saves the versions you had in the tools\\backup folder first. Restore "
     "tools puts them back. Updating is only possible while no download runs. "
     "About shows every version as x.y.z (yt-dlp keeps its date version)."),
    ("Start with Windows and the tray",
     "Settings has Start Video Downloader when I sign in to Windows (off by "
     "default, installed app only). When Windows starts it, the app waits in "
     "the tray (the notification area near the clock) without a window, and "
     "nothing downloads until you start it. Click the tray icon, or right-click "
     "it and choose Open, to see the window.\n\n"
     "Minimizing the window also sends it to the tray instead of the taskbar. "
     "The X button still quits the app, and asks first if a download is "
     "running. Right-click the tray icon and choose Quit to close it from there.\n\n"
     "Only one copy of the app runs at a time. Starting it again (from the "
     "desktop shortcut, say) brings the running window back."),
    ("Several downloads at once",
     "Settings has Downloads at the same time, from 1 to 3 (1 is the "
     "default). With 2 or 3, that many downloads run together, each with its "
     "own progress, speed and time left, and the Downloads page shows their "
     "total speed at the bottom right (also for one download). Raising the number starts more waiting "
     "downloads at once. Lowering it never stops a running download: it only "
     "keeps new ones waiting.\n\n"
     "Pause queue pauses all running downloads. The speed limit applies to "
     "each download, so with 3 downloads and a limit of 300 KB/s they use up "
     "to 900 KB/s together. Downloads from the same website start without "
     "waiting for each other; the wait setting (10 s by default, or Off) only applies between a "
     "finished download and the next start. More requests at once can look "
     "more like a robot to a website, so keep 1 if you worry about that."),
    ("Speed, notifications and shutting down",
     "Settings can limit the download speed, so a slow connection stays usable "
     "for other things. It applies to the next download that starts.\n\n"
     "When all downloads finish, the app can do nothing, close, or shut down "
     "the PC. Shutting down waits 60 seconds and has a Cancel button. This "
     "choice is forgotten when the app closes, so a forgotten setting can't "
     "shut the PC down another day. A notification can also tell you when the "
     "whole queue is done."),
    ("Appearance",
     "Settings has a Theme (Dark, Light or System) and a Text size (Small, "
     "Normal or Large). They change the whole app at once. System follows "
     "the Windows setting, and changes when Windows changes."),
    ("Files, logs and settings",
     "Downloads go to the folder you choose. The Logs page shows what the app "
     "did, to help find problems. Remove personal details before sharing a "
     "log or a screenshot.\n\n"
     "Settings, the download history and the log files are kept on your "
     "computer, in the app's own data folders. Clear history and Reset all "
     "settings in Settings never delete downloaded files."),
    ("Privacy",
     "The app contacts only the websites you download from, and GitHub when "
     "it checks for a yt-dlp update. It sends no information about you. "
     "Cookies and account data are never stored."),
]



@dataclass(frozen=True)
class Mark:
    """A small tag that names one part inside the step's bright area."""

    target: str
    label: str
    pointer: str = "down"        # down: the tag is above its part


@dataclass(frozen=True)
class Step:
    screen: str      # the page shown: downloads or new (app/ui/guide/demo.py)
    target: str      # the part of that page the bubble points at
    pointer: str     # see app/ui/guide/bubble.py: ul, ur, dl, dr, up, down, ...
    title: str
    text: str
    marks: tuple[Mark, ...] = ()
    width: int = 0               # the bubble's width; 0 = the usual one


@dataclass(frozen=True)
class Section:
    title: str
    steps: list[Step]


# The first-run guide. Each section is a short walk through simulated pages.
GUIDE = [
    Section("Add a video", [
        Step("downloads", "new_button", "ur", "Start a new download",
             "Everything starts on the Downloads page. Click New download."),
        Step("new", "source", "ul", "Choose the source",
             "YouTube is for YouTube links. Video link is for videos on other "
             "websites. If you paste a link that belongs to the other source, "
             "the app offers to switch."),
        Step("new", "link", "up", "Paste the link and get the details",
             "Paste the video address and click Get details. The app reads the "
             "title and the qualities that are available. Nothing is "
             "downloaded yet."),
        Step("new", "type_quality", "up", "Video or audio, and quality",
             "Download type: Video with audio, Video without audio or Audio "
             "only. Quality is the highest quality you accept. The app takes "
             "the best one that is not higher."),
        Step("new", "format", "up", "Format",
             "Original keeps the file as the website provides it. MP4 and MKV "
             "are for video. MP3, M4A and Opus are for audio."),
        Step("new", "save", "down", "Folder and file name",
             "Save to is the folder. Browse lets you pick another one or use "
             "a recent one. File name is optional: it is the video's title if "
             "you leave it empty."),
        Step("new", "download", "dl", "Download",
             "Click Download. The video joins the queue on the Downloads page "
             "and starts when its turn comes."),
    ]),
    Section("Your downloads", [
        Step("downloads", "table_rows", "up", "The list",
             "Every download is a row with its name, status, size, speed and "
             "time. Click a name to see its details."),
        Step("downloads", "row_running", "up", "A running download",
             "The bar shows how far it is, with the speed and the time left. "
             "Pause stops it so you can continue later, and Cancel stops it "
             "for good. Details (the i button) shows everything about the "
             "video: the link, the format and the folder.",
             (Mark("run_cancel", "Cancel", "up"), Mark("run_pause", "Pause", "down"),
              Mark("run_details", "Details", "down"),
              Mark("run_bar", "Progress", "down"),
              Mark("run_speed_time", "Speed and time left", "up"))),
        Step("downloads", "rows_queue", "up", "The queue",
             "Downloads run one at a time. The others wait their turn. Pause "
             "queue stops the waiting, and Resume queue starts it again. A "
             "paused download has a Resume button.",
             (Mark("queue_button", "Pause queue / Resume queue", "up"),
              Mark("wait_pause", "Pause", "down"),
              Mark("paused_resume", "Resume", "up"))),
        Step("downloads", "row_failed", "up", "A problem",
             "A download that failed shows Error. Click it, or the Retry "
             "button, to see the reason and to try again. Nothing is retried "
             "by itself unless you turned that on in Settings.",
             (Mark("err_link", "Error"), Mark("err_retry", "Retry"))),
        Step("downloads", "row_done", "down", "A finished download",
             "Open file opens it. The folder button shows it in its folder. "
             "Delete asks whether to only remove it from the list or also "
             "move the file to the Recycle Bin.",
             (Mark("done_delete", "Delete", "up"),
              Mark("done_folder", "Show in folder", "down"),
              Mark("done_open", "Open file", "up"))),
        Step("downloads", "filter", "up", "Search and filters",
             "Type to find a download by name. Filters narrows the list by "
             "status, website, type or format. Clear brings everything back."),
        Step("downloads", "clear_button", "ur", "History",
             "Finished downloads stay in the list. Clear history removes "
             "them from the list only: the files are not touched."),
    ]),
    Section("Playlists", [
        Step("question", "popup", "up", "Playlist links",
             "When a YouTube link names a video and a playlist, the app asks "
             "whether you want this video only or the whole playlist. If you "
             "choose the playlist, its videos are listed on this page."),
        Step("playlist", "playlist_list", "down", "Choose the videos",
             "Tick the videos you want. Select all ticks everything except "
             "what you already downloaded, Select none clears the ticks, and "
             "Select new videos only ticks the videos you don't have yet.",
             (), 640),
        Step("playlist", "playlist_list", "down", "The markers",
             "A marker under a video's name tells what the app knows: "
             "Already in the list (queued or downloading), Downloaded before, "
             "Downloaded in another folder, File found (the file is already "
             "in the folder) or New (new since the playlist was last read).",
             (), 640),
        Step("playlist", "playlist_options", "up", "Type, quality and format",
             "These apply to the whole list. File names can start with the "
             "playlist number, such as 03 - Title."),
        Step("playlist", "row_more", "down", "One video differently",
             "More options lets one video have its own type, quality or "
             "format. It can also read the video's exact qualities and size. "
             "That is slow on purpose, to be gentle with the website."),
        Step("playlist", "playlist_add", "dl", "Add to downloads",
             "Add to downloads puts the ticked videos in the queue. They "
             "download one after another, with a short wait between them. If "
             "files with the same names already exist, the app asks: Rename, "
             "Overwrite or Skip those."),
    ]),
    Section("Quick tour", [
        Step("downloads", "nav_logs", "left", "Logs",
             "Shows what the app did, to help find out why something failed. "
             "Remove personal details before sharing a log."),
        Step("downloads", "nav_settings", "left", "Settings",
             "Your usual folders and formats, the playlist options, the "
             "connection and safety choices, the speed limit, the theme and text size, and "
             "clearing the history."),
        Step("downloads", "nav_help", "left", "Help",
             "Short explanations, and this guide again whenever you want it."),
        Step("downloads", "nav_about", "left", "About",
             "The app version, and updating yt-dlp when a website stops "
             "working."),
    ]),
]
