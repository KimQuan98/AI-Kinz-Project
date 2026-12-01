# ────────────────────────────────────────────────────────────────────────────
# AI Kinz Video & Image Editor — Production Build Script
# Run from the video_editor/ directory:
#   cd "Project AI Generate\video_editor"
#   powershell -ExecutionPolicy Bypass -File build\build.ps1
# ────────────────────────────────────────────────────────────────────────────

$ErrorActionPreference = "Stop"
$APP_DIR  = Split-Path -Parent $PSScriptRoot    # video_editor/
$BUILD_DIR = $PSScriptRoot                        # video_editor/build/

Write-Host ""
Write-Host "═══════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "   AI Kinz Editor — Production Build v1.0.0   " -ForegroundColor White
Write-Host "═══════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host ""

# ── Step 1: verify Python environment ───────────────────────────────────────
Write-Host "[1/6] Checking Python environment…" -ForegroundColor Yellow
$py = python --version 2>&1
Write-Host "      $py" -ForegroundColor Gray

$required = @("PyQt6", "cv2", "PIL", "rembg", "imageio_ffmpeg", "pyinstaller")
foreach ($pkg in $required) {
    $check = python -c "import $pkg; print('ok')" 2>&1
    if ($check -ne "ok") {
        Write-Host "      Missing: $pkg — installing…" -ForegroundColor Red
        pip install $pkg -q
    }
}
Write-Host "      All dependencies OK" -ForegroundColor Green

# ── Step 2: generate icon ───────────────────────────────────────────────────
Write-Host ""
Write-Host "[2/6] Generating application icon…" -ForegroundColor Yellow
Set-Location $APP_DIR
python build\generate_icon.py
if (-not (Test-Path "build\icon.ico")) {
    Write-Host "      ERROR: icon.ico not created" -ForegroundColor Red; exit 1
}
Write-Host "      Icon created OK" -ForegroundColor Green

# ── Step 3: generate splash screen ─────────────────────────────────────────
Write-Host ""
Write-Host "[3/6] Generating splash screen…" -ForegroundColor Yellow
python build\generate_splash.py
if (-not (Test-Path "build\splash.png")) {
    Write-Host "      ERROR: splash.png not created" -ForegroundColor Red; exit 1
}
Write-Host "      Splash created OK" -ForegroundColor Green

# ── Step 4: create wizard banner (BMP for Inno Setup) ──────────────────────
Write-Host ""
Write-Host "[4/6] Creating Inno Setup wizard banner…" -ForegroundColor Yellow
python -c "
from PIL import Image, ImageDraw, ImageFont
import os
img = Image.new('RGB', (164, 314), (13, 17, 23))
draw = ImageDraw.Draw(img)
draw.rectangle([0, 0, 164, 314], fill=(13, 17, 23))
draw.rectangle([0, 0, 4, 314], fill=(233, 69, 96))
try:
    fnt = ImageFont.truetype(os.path.join(os.environ.get('WINDIR','C:/Windows'),'Fonts','arialbd.ttf'), 20)
except: fnt = ImageFont.load_default()
draw.text((18, 130), 'AI', font=fnt, fill=(240,246,252))
draw.text((18, 155), 'KINZ', font=fnt, fill=(233,69,96))
img.save('build/wizard_banner.bmp', 'BMP')
print('Wizard banner OK')
"
Write-Host "      Banner created OK" -ForegroundColor Green

# ── Step 5: PyInstaller build ───────────────────────────────────────────────
Write-Host ""
Write-Host "[5/6] Running PyInstaller (this takes 3-7 minutes)…" -ForegroundColor Yellow

# Clean previous build
if (Test-Path "dist\AIKinzEditor") { Remove-Item -Recurse -Force "dist\AIKinzEditor" }
if (Test-Path "build\AIKinzEditor") { Remove-Item -Recurse -Force "build\AIKinzEditor" }

$pyinstallerResult = pyinstaller build\ai_kinz_editor.spec --noconfirm 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "PyInstaller FAILED:" -ForegroundColor Red
    $pyinstallerResult | Select-Object -Last 20 | Write-Host
    exit 1
}

$exePath = "dist\AIKinzEditor\AIKinzEditor.exe"
if (-not (Test-Path $exePath)) {
    Write-Host "      ERROR: $exePath not found after build" -ForegroundColor Red; exit 1
}
$sizeMB = [math]::Round((Get-Item $exePath).Length / 1MB, 1)
Write-Host "      Built OK — exe: $sizeMB MB" -ForegroundColor Green

$distSize = [math]::Round((Get-ChildItem "dist\AIKinzEditor" -Recurse | Measure-Object -Property Length -Sum).Sum / 1MB)
Write-Host "      Total bundle size: $distSize MB" -ForegroundColor Gray

# ── Step 6: Inno Setup installer (optional) ─────────────────────────────────
Write-Host ""
Write-Host "[6/6] Creating Windows installer…" -ForegroundColor Yellow

$innoPath = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($innoPath) {
    Write-Host "      Found Inno Setup at: $innoPath" -ForegroundColor Gray
    & $innoPath "build\installer.iss" /Q
    if ($LASTEXITCODE -eq 0) {
        $installerFile = Get-ChildItem "dist\AIKinzEditor_Setup*.exe" | Select-Object -First 1
        if ($installerFile) {
            $installerMB = [math]::Round($installerFile.Length / 1MB, 1)
            Write-Host "      Installer: $($installerFile.Name) ($installerMB MB)" -ForegroundColor Green
        }
    } else {
        Write-Host "      Inno Setup compilation failed — check build\installer.iss" -ForegroundColor Red
    }
} else {
    Write-Host "      Inno Setup not found — skipping installer." -ForegroundColor Yellow
    Write-Host "      Download: https://jrsoftware.org/isdl.php" -ForegroundColor Gray
    Write-Host "      Then re-run this script to create the installer." -ForegroundColor Gray
}

# ── Summary ─────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "═══════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "   BUILD COMPLETE" -ForegroundColor Green
Write-Host ""
Write-Host "   Executable : dist\AIKinzEditor\AIKinzEditor.exe"
Write-Host "   Bundle dir : dist\AIKinzEditor\"
if ($innoPath) {
    Write-Host "   Installer  : dist\AIKinzEditor_Setup_v1.0.0.exe"
}
Write-Host "═══════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host ""
Write-Host "To test the build:  .\dist\AIKinzEditor\AIKinzEditor.exe" -ForegroundColor White
