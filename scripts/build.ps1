# Builds the packaged app: dist\VideoDownloader\VideoDownloader.exe
# Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1
# Add -Zip to also make dist\VideoDownloader-<version>-portable.zip
param([switch]$Zip)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)
$py = ".\.venv\Scripts\python.exe"

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Check($what) {
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE). Copy the text above and send it." }
}

if (-not (Test-Path $py)) { throw "No .venv found. Run this from the project folder." }

Step "1/5 Checking the tools folder"
$needed = "yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe"
$missing = $needed | Where-Object { -not (Test-Path ".\tools\$_") }
if ($missing) { throw "Missing in tools: $($missing -join ', ')" }

Step "2/5 Installing PyInstaller into .venv (once; needs internet)"
& $py -m pip install --disable-pip-version-check pyinstaller
Check "pip install"
& $py -m PyInstaller --version

Step "3/5 Building (a few minutes)"
& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build\pyinstaller packaging\VideoDownloader.spec
Check "PyInstaller"

$out = ".\dist\VideoDownloader"
Step "4/5 Copying the tools"
New-Item -ItemType Directory -Force "$out\tools" | Out-Null
foreach ($name in $needed) { Copy-Item ".\tools\$name" "$out\tools\$name" -Force }

Step "5/5 Checking the result"
$ok = $true
if (-not (Test-Path "$out\VideoDownloader.exe")) { Write-Host "MISSING: VideoDownloader.exe" -ForegroundColor Red; $ok = $false }
$svg = Get-ChildItem $out -Recurse -Filter "qsvg*.dll" -ErrorAction SilentlyContinue
if (-not $svg) { Write-Host "MISSING: the SVG picture plugin (qsvg.dll)" -ForegroundColor Red; $ok = $false }
if (-not (Test-Path "$out\_internal\app\ui\assets\check.svg")) { Write-Host "MISSING: app images" -ForegroundColor Red; $ok = $false }
if (-not $ok) { throw "The build is incomplete. Copy the lines above and send them." }

$bytes = (Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum
Write-Host ("Folder size: {0:N0} MB" -f ($bytes / 1MB))

if ($Zip) {
    $version = (& $py -c "from app.version import APP_VERSION; print(APP_VERSION)").Trim()
    $zipFile = ".\dist\VideoDownloader-$version-portable.zip"
    if (Test-Path $zipFile) { Remove-Item $zipFile }
    Compress-Archive -Path $out -DestinationPath $zipFile
    Write-Host ("Zip: {0} ({1:N0} MB)" -f $zipFile, ((Get-Item $zipFile).Length / 1MB))
}

Write-Host ""
Write-Host "Done: $out\VideoDownloader.exe" -ForegroundColor Green
