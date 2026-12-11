# PyInstaller recipe for the packaged app (folder mode, no console window).
# Run it through scripts\build.ps1, not by hand.
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from app.version import APP_NAME, APP_VERSION

numbers = [int(n) for n in re.findall(r"\d+", APP_VERSION.split(" ")[0])][:4]
numbers += [0] * (4 - len(numbers))
dotted = ".".join(str(n) for n in numbers)

# The "Details" tab of the .exe file: name and version.
version_file = None
try:
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable,
        VarFileInfo, VarStruct, VSVersionInfo)
    info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=tuple(numbers), prodvers=tuple(numbers),
                          mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1,
                          subtype=0x0, date=(0, 0)),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("FileDescription", APP_NAME),
                StringStruct("FileVersion", dotted),
                StringStruct("InternalName", "VideoDownloader"),
                StringStruct("OriginalFilename", "VideoDownloader.exe"),
                StringStruct("ProductName", APP_NAME),
                StringStruct("ProductVersion", dotted),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ])
    out = ROOT / "build" / "version_info.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(str(info), encoding="utf-8")
    version_file = str(out)
except Exception as error:          # the file details are nice to have only
    print("WARNING: no version details in the exe:", error)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "app" / "ui" / "assets"), "app/ui/assets")],
    hiddenimports=["PySide6.QtSvg"],       # the tick-box picture is an SVG
    excludes=["tkinter", "pytest", "unittest"],
    noarchive=False,
)
# Qt files this app never uses (no QML, no PDF, no software OpenGL, no on-screen
# keyboard, no Qt translations). Dropping them makes the app folder and the
# installer smaller. If the built app ever fails to start, empty these lists.
DROP_BINARIES = {"opengl32sw.dll", "d3dcompiler_47.dll", "qpdf.dll",
                 "qtvirtualkeyboardplugin.dll"}
DROP_PREFIXES = ("qt6quick", "qt6qml", "qt6pdf", "qt6virtualkeyboard")


def _wanted_binary(entry):
    name = Path(entry[0]).name.lower()
    return name not in DROP_BINARIES and not name.startswith(DROP_PREFIXES)


def _wanted_data(entry):
    return "translations" not in entry[0].replace("\\", "/").split("/")


a.binaries = [b for b in a.binaries if _wanted_binary(b)]
a.datas = [d for d in a.datas if _wanted_data(d)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="VideoDownloader",
    console=False,
    icon=str(ROOT / "app" / "ui" / "assets" / "app.ico"),
    version=version_file,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="VideoDownloader", upx=False)
