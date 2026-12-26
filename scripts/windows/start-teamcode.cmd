@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-teamcode.ps1"
set "rc=%errorlevel%"
pause
exit /b %rc%
