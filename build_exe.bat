@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install.bat before building JARVIS.
  exit /b 1
)
".venv\Scripts\python.exe" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
  echo Install PyInstaller 6 in the JARVIS environment before building.
  exit /b 1
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --onedir --contents-directory . --windowed --name JARVIS --icon "assets\jarvis.ico" --add-data "assets;assets" --add-data "plugins;plugins" --add-data "core\prompt.txt;core" --hidden-import pyttsx3.drivers.sapi5 jarvis.py
exit /b %errorlevel%
