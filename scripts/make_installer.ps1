# Makes the installer: dist\installer\VideoDownloader-Setup-<version>.exe
# Needs Inno Setup 6 (free): winget install JRSoftware.InnoSetup
# Build the app first (scripts\build.ps1), then run from the project folder:
#   powershell -ExecutionPolicy Bypass -File .\scripts\make_installer.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$py = ".\.venv\Scripts\python.exe"

$candidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe")
$iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    throw "Inno Setup 6 was not found. Install it (free) from https://jrsoftware.org/isdl.php or run: winget install JRSoftware.InnoSetup"
}
if (-not (Test-Path ".\dist\VideoDownloader\VideoDownloader.exe")) {
    throw "No build found. Run scripts\build.ps1 first."
}
if (Test-Path ".\dist\VideoDownloader\tools") {
    Write-Host "Note: the build contains a tools folder; the installer leaves it out." -ForegroundColor Yellow
}

$version = (& $py -c "from app.version import APP_VERSION; print(APP_VERSION)").Trim()

# The installer takes its name from app\version.py, but its content from the
# build. If the version was changed after the build, they would not match.
$expected = (& $py -c "import re; from app.version import APP_VERSION as v; n=[int(x) for x in re.findall(r'\d+', v.split(' ')[0])][:4]; n+=[0]*(4-len(n)); print('.'.join(map(str,n)))").Trim()
$built = (Get-Item ".\dist\VideoDownloader\VideoDownloader.exe").VersionInfo.FileVersion
if ($built -ne $expected) {
    throw "The build is version $built but app\version.py says $expected. Run scripts\build.ps1 again, then this script."
}
Write-Host "Making the installer for version $version ..." -ForegroundColor Cyan
& $iscc "/DAppVersion=$version" ".\packaging\VideoDownloader.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed (exit code $LASTEXITCODE). Copy the text above and send it." }

$file = ".\dist\installer\VideoDownloader-Setup-$version.exe"
$hash = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
"$hash  VideoDownloader-Setup-$version.exe" | Set-Content "$file.sha256" -Encoding ascii
Write-Host ("Installer: {0} ({1:N0} MB)" -f $file, ((Get-Item $file).Length / 1MB)) -ForegroundColor Green
Write-Host "SHA-256:   $hash"
