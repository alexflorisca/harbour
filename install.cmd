@echo off
rem Installs Harbour on this computer, or updates it. Double-click it, or run it with --yes or --no-start.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set result=%errorlevel%
rem Keeps the window open to read when it was opened with a double-click.
echo %cmdcmdline% | find /i "%~f0" >nul && pause
exit /b %result%
