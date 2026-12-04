@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install.bat to set up JARVIS.
  exit /b 1
)
".venv\Scripts\python.exe" jarvis.py
exit /b %errorlevel%
