# Copies your normal (unmodded) Slay the Spire 2 progress into the modded save slot, once.
# Close the game first. A full backup of all saves is made in save_backups\ before anything changes.
param([string]$GameDir = "D:\SteamLibrary\steamapps\common\Slay the Spire 2")
$ErrorActionPreference = "Stop"
if (Get-Process SlayTheSpire2 -ErrorAction SilentlyContinue) {
    Write-Host "Slay the Spire 2 is still running. Close it, then run this again." -ForegroundColor Yellow
    exit 1
}
$saves = Join-Path $env:APPDATA "SlayTheSpire2\steam"
$backup = Join-Path $PSScriptRoot ("save_backups\steam_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Force $backup | Out-Null
Copy-Item "$saves\*" $backup -Recurse -Force
Write-Host "Backed up saves to $backup"

& (Join-Path $PSScriptRoot "install_mod.ps1") -GameDir $GameDir
New-Item -ItemType File -Force (Join-Path $GameDir "mods\sts2agent\restore_progress.flag") | Out-Null
Write-Host ""
Write-Host "Ready. Start Slay the Spire 2: your normal progress will be copied into the modded profile on startup." -ForegroundColor Green
