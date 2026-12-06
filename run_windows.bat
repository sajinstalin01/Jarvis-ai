@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  where python >nul 2>nul
  if errorlevel 1 goto python_error
  set "PYTHON_CMD=python"
) else (
  set "PYTHON_CMD=py"
)

if not exist ".venv\Scripts\python.exe" (
  %PYTHON_CMD% -m venv .venv
  if errorlevel 1 goto error
)
call .venv\Scripts\activate.bat
if /i not "%~1"=="--install-only" (
  if exist .git (
    echo.
    echo Checking GitHub for JARVIS updates using update_config.json...
    ".venv\Scripts\python.exe" auto_update.py
    if errorlevel 1 echo Update was skipped or failed. JARVIS will still start.
    echo.
  ) else (
    echo This folder is not a Git checkout. GitHub auto-update is unavailable.
  )
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 echo Warning: pip upgrade failed; continuing...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 if /i "%~1"=="--install-only" exit /b 1
if errorlevel 1 echo Warning: dependency installation failed; check the output above.

if not exist .env if exist .env.example copy .env.example .env
if /i "%~1"=="--install-only" (
  powershell.exe -NoProfile -NonInteractive -Command "$root = (Get-Location).Path; $menu = [Environment]::GetFolderPath('Programs'); $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $menu 'JARVIS.lnk')); $link.TargetPath = Join-Path $root '.venv\Scripts\pythonw.exe'; $link.Arguments = [char]34 + (Join-Path $root 'jarvis.py') + [char]34; $link.WorkingDirectory = $root; $link.IconLocation = Join-Path $root 'assets\jarvis.ico'; $link.Save()"
  if errorlevel 1 exit /b 1
  exit /b 0
)


".venv\Scripts\python.exe" jarvis.py
set "JARVIS_EXIT_CODE=%errorlevel%"
if not "%JARVIS_EXIT_CODE%"=="0" echo JARVIS exited with code %JARVIS_EXIT_CODE%. See the error above.
pause
exit /b %JARVIS_EXIT_CODE%

:python_error
echo Python was not found. Install Python 3.10+ and enable Add Python to PATH.
pause
exit /b 1

:error
echo Could not create the virtual environment. Check your Python installation.
pause
exit /b 1
