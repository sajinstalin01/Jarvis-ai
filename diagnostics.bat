@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install.bat before running diagnostics.
  exit /b 1
)
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 exit /b %errorlevel%
".venv\Scripts\python.exe" -m unittest discover -s tests
exit /b %errorlevel%
