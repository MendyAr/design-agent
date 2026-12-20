@echo off
rem Double-click to get the newest Design Agent version from GitHub.
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1"
echo.
pause
