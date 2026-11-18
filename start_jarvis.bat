@echo off
rem Starts Jarvis voice control. Leave this window open while you play.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m jarvis.main %*
pause
