# Build Script for Windows — MOUSSAHAMDI Notebook 1.0.0 Gold (www.moussahamdi.com)
# Produces:
#   1. Standalone PyInstaller bundle:  notebook_app/dist/MOUSSAHAMDI-Notebook/MOUSSAHAMDI-Notebook.exe
#   2. Portable Release ZIP (with one-click Start Menu/Desktop installer script):
#      notebook_app/release/MOUSSAHAMDI-Notebook-1.0.0-Gold-Windows-x64-Portable.zip
#   3. Official Setup Wizard EXE (when Inno Setup `iscc` is installed):
#      notebook_app/release/MOUSSAHAMDI-Notebook-1.0.0-Gold-Setup-Windows-x64.exe

param(
    [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$PkgDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppDir = Split-Path -Parent $PkgDir
$DistDir = Join-Path $AppDir "dist"
$BuildDir = Join-Path $AppDir "build"
$ReleaseDir = Join-Path $AppDir "release"

New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null

Write-Host "[1/4] Generating crisp Gold edition icons..." -ForegroundColor Cyan
& $PythonExe (Join-Path $AppDir "assets\generate_icons.py")

Write-Host "[2/4] Building Windows GUI binary via PyInstaller..." -ForegroundColor Cyan
& $PythonExe -m PyInstaller --noconfirm --clean `
    --distpath $DistDir `
    --workpath $BuildDir `
    (Join-Path $PkgDir "moussahamdi_notebook.spec")

$BundleDir = Join-Path $DistDir "MOUSSAHAMDI-Notebook"

# Add a convenient one-click user installer & uninstaller inside the Portable package!
$InstallBat = @'
@echo off
title MOUSSAHAMDI Notebook 1.0.0 Gold - Quick Installer
echo ============================================================
echo   MOUSSAHAMDI Notebook 1.0.0 Gold (Free Edition)
echo   Official Website: https://www.moussahamdi.com
echo ============================================================
set "TARGET=%LOCALAPPDATA%\MOUSSAHAMDI\Notebook"
echo Installing to: %TARGET%
if not exist "%TARGET%" mkdir "%TARGET%"
xcopy /E /I /Y "%~dp0*" "%TARGET%\" >nul
powershell -NoProfile -Command "$s=(New-Object -COM WScript.Shell); $d=$s.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\MOUSSAHAMDI Notebook.lnk'); $d.TargetPath='%TARGET%\MOUSSAHAMDI-Notebook.exe'; $d.WorkingDirectory='%TARGET%'; $d.Description='MOUSSAHAMDI Notebook 1.0.0 Gold - www.moussahamdi.com'; $d.Save(); $sm=[Environment]::GetFolderPath('Programs') + '\MOUSSAHAMDI Notebook'; New-Item -ItemType Directory -Force -Path $sm | Out-Null; $m=$s.CreateShortcut($sm + '\MOUSSAHAMDI Notebook 1.0.0 Gold.lnk'); $m.TargetPath='%TARGET%\MOUSSAHAMDI-Notebook.exe'; $m.WorkingDirectory='%TARGET%'; $m.Save()"
echo.
echo [OK] Installed successfully! Desktop & Start Menu shortcuts created.
echo Launching MOUSSAHAMDI Notebook 1.0.0 Gold...
start "" "%TARGET%\MOUSSAHAMDI-Notebook.exe"
pause
'@
Set-Content -Path (Join-Path $BundleDir "Install-MOUSSAHAMDI-Notebook.bat") -Value $InstallBat -Encoding ASCII

Write-Host "[3/4] Packaging Portable Windows ZIP..." -ForegroundColor Cyan
$ZipPath = Join-Path $ReleaseDir "MOUSSAHAMDI-Notebook-1.0.0-Gold-Windows-x64-Portable.zip"
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
& $PythonExe -c "import shutil, pathlib; shutil.make_archive(str(pathlib.Path(r'$ZipPath').with_suffix('')), 'zip', r'$BundleDir')"
Write-Host "  -> Created: $ZipPath" -ForegroundColor Green

Write-Host "[4/4] Checking Inno Setup (ISCC.exe) for Setup EXE..." -ForegroundColor Cyan
$Iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $Iscc) {
    foreach ($cand in @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )) {
        if (Test-Path $cand) { $Iscc = $cand; break }
    }
}
if ($Iscc) {
    & $Iscc (Join-Path $PkgDir "windows_installer.iss")
    Write-Host "  -> Official Windows Setup EXE created in $ReleaseDir" -ForegroundColor Green
} else {
    Write-Host "  [INFO] Inno Setup not installed locally; Portable ZIP + Quick Installer BAT ready. Install Inno Setup 6 or run GitHub Actions to produce the Setup EXE." -ForegroundColor Yellow
}
