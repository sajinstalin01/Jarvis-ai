@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install.bat before applying updates.
  exit /b 1
)
".venv\Scripts\python.exe" auto_update.py
if errorlevel 1 exit /b %errorlevel%
".venv\Scripts\python.exe" -m pip install -r requirements.txt
exit /b %errorlevel%
