@echo off
rem Close Slay the Spire 2 first. Copies your normal progress into the modded save slot (once).
cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File restore_progress.ps1
pause
