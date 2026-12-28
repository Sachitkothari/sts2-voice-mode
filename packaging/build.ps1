# Builds the downloadable app into dist\Jarvis. Doesn't need the game.
# Needs the .NET 9 SDK and a Python with packaging\requirements-build.txt installed.
param([string]$Python = "python", [string]$Dotnet = "dotnet")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
Set-Location $root
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed." } }

# An empty GameData makes the mod compile against reference assemblies, so every build is the same.
& $Dotnet build mod\sts2agent.csproj -c Release --nologo -v q "-p:GameData=none" -clp:ErrorsOnly
Check "Mod build"
New-Item -ItemType Directory -Force build\mod | Out-Null
Copy-Item mod\bin\Release\net9.0\sts2agent.dll, mod\sts2agent.json, mod\LICENSE build\mod -Force

if (-not (Test-Path build\models\whisper\base.en\model.bin)) {
    & $Python packaging\fetch_models.py build\models
    Check "Model download"
}
& $Python -m PyInstaller packaging\jarvis.spec --noconfirm --log-level WARN --distpath dist --workpath build\pyinstaller
Check "PyInstaller"
