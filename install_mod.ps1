# Builds the voice-control bridge mod and copies it into the game's mods folder.
# Usage:  powershell -ExecutionPolicy Bypass -File install_mod.ps1 [-GameDir "D:\SteamLibrary\steamapps\common\Slay the Spire 2"]
param(
    [string]$GameDir = "D:\SteamLibrary\steamapps\common\Slay the Spire 2"
)
$ErrorActionPreference = "Stop"
$modSrc = Join-Path $PSScriptRoot "mod"

dotnet build (Join-Path $modSrc "sts2agent.csproj") -c Release --nologo -v q "-p:GameDir=$GameDir"
if ($LASTEXITCODE -ne 0) { throw "Mod build failed." }

$dest = Join-Path $GameDir "mods\sts2agent"
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item (Join-Path $modSrc "bin\Release\net9.0\sts2agent.dll") $dest -Force
Copy-Item (Join-Path $modSrc "sts2agent.json") $dest -Force
Write-Host "Installed to $dest"
