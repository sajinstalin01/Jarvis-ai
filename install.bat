@echo off
setlocal
call "%~dp0run_windows.bat" --install-only
exit /b %errorlevel%
