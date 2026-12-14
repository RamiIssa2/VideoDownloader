; Inno Setup script for the Video Downloader installer.
; Build it with scripts\make_installer.ps1 (it passes the version in).
; The installer does NOT contain the tools (yt-dlp, ffmpeg, deno): the app
; downloads them on its first start.

#ifndef AppVersion
  #define AppVersion "0.0"
#endif
#define AppName "Video Downloader"
#define AppExe "VideoDownloader.exe"

[Setup]
; A fixed id: a newer installer replaces the older install in place.
AppId={{E06869A7-28EE-4F2A-8495-F770B8B9E45C}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisherURL=https://github.com/RamiIssa2/VideoDownloader
; Installs for the current user only: no administrator prompt, and the
; program folder stays writable (the yt-dlp updater and the tools need that).
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
WizardImageFile=installer\wizard_side_100.bmp,installer\wizard_side_150.bmp
WizardSmallImageFile=installer\wizard_small_100.bmp,installer\wizard_small_150.bmp
SetupIconFile=..\app\ui\assets\app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename=VideoDownloader-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
; Updating while the app runs: ask it to close, and start it again after.
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\VideoDownloader\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "tools\*"

[Icons]
; AppUserModelID = the identity the app sets for itself (app\main.py), so Windows
; ties the shortcut, the taskbar button and its icon together.
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "VideoDownloader.App"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon; AppUserModelID: "VideoDownloader.App"

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName}"; Flags: nowait postinstall skipifsilent

; Started by the app's self-update (the installer gets /LAUNCH=1): the app
; starts again after a silent install.
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: LaunchAfterUpdate

[UninstallDelete]
; The tools were downloaded by the app, so the uninstaller doesn't know them.
Type: filesandordirs; Name: "{app}\tools"

[Code]
function LaunchAfterUpdate: Boolean;
begin
  Result := ExpandConstant('{param:LAUNCH|0}') = '1';
end;

// Asks, when uninstalling, whether the settings, history and logs go too.
// Keeping them is the default. A silent uninstall always keeps them.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usUninstall then
    // "Start with Windows" entry of this user (if the setting was on).
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run',
                   'VideoDownloader');
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\VideoDownloader');
    if DirExists(DataDir) and not UninstallSilent then
    begin
      if MsgBox('Also delete your settings, download history and logs?' + #13#10 +
                'Your downloaded videos are never deleted.' + #13#10#13#10 +
                'Choose No to keep them for a later install.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;
