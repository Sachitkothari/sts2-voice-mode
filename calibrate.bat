@echo off
rem Redo the microphone setup (Jarvis asks you to say one sentence).
cd /d "%~dp0"
".venv\Scripts\python.exe" -m jarvis.main --calibrate
pause
