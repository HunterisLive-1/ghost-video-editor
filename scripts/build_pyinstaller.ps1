# Standalone Windows build with PyInstaller.
# Uses project .venv only.
#
#   .\.venv\Scripts\python -m pip install -r requirements.txt
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_pyinstaller.ps1
#
# Output: dist\GhostEditor\GhostEditor.exe (distribute the whole GhostEditor folder).
# Preview still needs VLC 64-bit installed separately (same as dev).

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $ProjectRoot

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "ERROR: .venv not found. Create venv, then: pip install -r requirements.txt" -ForegroundColor Red
    exit 1
}

$python = $VenvPython
Write-Host "Using venv: $python"
Write-Host "Project: $ProjectRoot"

try {
    & $python -c "import PyInstaller" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "missing" }
}
catch {
    Write-Host "Installing deps from requirements.txt (includes PyInstaller) …"
    & $python -m pip install -q -r (Join-Path $ProjectRoot "requirements.txt")
}

function Ensure-ProjectFfmpeg {
    $ffmpegDir = Join-Path $ProjectRoot "ffmpeg"
    $ffExe = Join-Path $ffmpegDir "ffmpeg.exe"
    $ffProbe = Join-Path $ffmpegDir "ffprobe.exe"
    if ((Test-Path $ffExe) -and (Test-Path $ffProbe)) {
        return $true
    }
    New-Item -ItemType Directory -Force -Path $ffmpegDir | Out-Null
    $url = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
    $tempRoot = Join-Path $env:TEMP "ghost-editor-ffmpeg-for-pyinstaller"
    if (Test-Path $tempRoot) {
        Remove-Item -Recurse -Force $tempRoot
    }
    New-Item -ItemType Directory -Force -Path $tempRoot | Out-Null
    $zip = Join-Path $tempRoot "ffmpeg-win64-gpl.zip"
    Write-Host "Downloading BtbN FFmpeg (win64 gpl) into ffmpeg\ …"
    try {
        $ProgressPreference = "SilentlyContinue"
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    }
    catch {
        Write-Host "ERROR: Could not download FFmpeg. Place ffmpeg.exe and ffprobe.exe in `"$ffmpegDir\`". $($_)" -ForegroundColor Red
        return $false
    }
    Expand-Archive -Path $zip -DestinationPath $tempRoot -Force
    $foundFfmpeg = Get-ChildItem -Path $tempRoot -Recurse -File -Filter "ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    $foundProbe = Get-ChildItem -Path $tempRoot -Recurse -File -Filter "ffprobe.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $foundFfmpeg -or -not $foundProbe) {
        Write-Host "ERROR: Archive missing ffmpeg.exe / ffprobe.exe. Put them in `"$ffmpegDir\`"." -ForegroundColor Red
        return $false
    }
    Copy-Item -LiteralPath $foundFfmpeg.FullName -Destination $ffExe -Force
    Copy-Item -LiteralPath $foundProbe.FullName -Destination $ffProbe -Force
    Write-Host "FFmpeg + ffprobe ready under: $ffmpegDir"
    return $true
}

if (-not (Ensure-ProjectFfmpeg)) { exit 1 }

$uiRes = Join-Path $ProjectRoot "ui\resources"
$dataUi = "$uiRes;ui/resources"

$ffexe = Join-Path $ProjectRoot "ffmpeg\ffmpeg.exe"
$ffprobe = Join-Path $ProjectRoot "ffmpeg\ffprobe.exe"
$binFfmpeg = "$ffexe;ffmpeg"
$binProbe = "$ffprobe;ffmpeg"

$iconPath = Join-Path $ProjectRoot "icon.ico"
$pyiArgs = @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--windowed",
    "--name", "GhostEditor",
    "--distpath", "dist",
    "--workpath", "build"
)
if (Test-Path $iconPath) {
    $pyiArgs += @("--icon", $iconPath)
}
$pyiArgs += @(
    "--add-data", $dataUi,
    "--add-binary", $binFfmpeg,
    "--add-binary", $binProbe,
    "--collect-all", "PySide6",
    "--collect-all", "onnxruntime",
    "--collect-all", "faster_whisper",
    "--collect-all", "yt_dlp",
    "--collect-submodules", "google.genai",
    "--copy-metadata", "google-genai",
    "--copy-metadata", "pydantic",
    "--hidden-import", "loguru",
    "--hidden-import", "dotenv",
    "--hidden-import", "PIL",
    "--hidden-import", "vlc",
    (Join-Path $ProjectRoot "main.py")
)

& $python @pyiArgs

if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host ""
Write-Host "Done. Run: dist\GhostEditor\GhostEditor.exe"
Write-Host "Ship the whole folder: dist\GhostEditor\"
