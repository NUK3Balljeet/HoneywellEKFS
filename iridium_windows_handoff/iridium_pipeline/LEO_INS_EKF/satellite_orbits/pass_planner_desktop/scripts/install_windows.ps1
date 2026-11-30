<#
.SYNOPSIS
  Builds the portable Iridium Pass Planner Windows executable, installs it to
  C:\IridiumPassPlanner, and creates a Desktop shortcut.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\install_windows.ps1 -Launch
#>
[CmdletBinding()]
param(
    [string]$InstallDir = "C:\IridiumPassPlanner",
    [switch]$Launch
)

$ErrorActionPreference = "Stop"
$AppDir = Split-Path -Parent $PSScriptRoot

Write-Host "=== Iridium Pass Planner — Windows Build & Install ===" -ForegroundColor Cyan

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js (v18+) is required. Install from https://nodejs.org/ and re-run."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "npm not found on PATH."
}

Push-Location $AppDir
try {
    Write-Host "[1/4] Installing dependencies..." -ForegroundColor Yellow
    npm install

    Write-Host "[2/4] Running SGP4 unit tests..." -ForegroundColor Yellow
    npm test

    Write-Host "[3/4] Packaging portable Windows executable..." -ForegroundColor Yellow
    npm run dist:win

    $ExeSrc = Join-Path $AppDir "dist\IridiumPassPlanner.exe"
    if (-not (Test-Path $ExeSrc)) {
        throw "Expected built executable not found at $ExeSrc"
    }

    Write-Host "[4/4] Installing to $InstallDir and creating Desktop shortcut..." -ForegroundColor Yellow
    New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
    $ExeDst = Join-Path $InstallDir "IridiumPassPlanner.exe"
    Copy-Item -Force $ExeSrc $ExeDst

    $DesktopDir = [Environment]::GetFolderPath("Desktop")
    $ShortcutPath = Join-Path $DesktopDir "Iridium Pass Planner.lnk"
    $Wsh = New-Object -ComObject WScript.Shell
    $Shortcut = $Wsh.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = $ExeDst
    $Shortcut.WorkingDirectory = $InstallDir
    $Shortcut.IconLocation = "$ExeDst,0"
    $Shortcut.Description = "Iridium Working-Satellite Pass Planner (SGP4)"
    $Shortcut.Save()

    Write-Host ""
    Write-Host "Installed: $ExeDst" -ForegroundColor Green
    Write-Host "Shortcut:  $ShortcutPath" -ForegroundColor Green

    if ($Launch) {
        Write-Host "Launching Iridium Pass Planner..." -ForegroundColor Cyan
        Start-Process $ExeDst
    }
} finally {
    Pop-Location
}
