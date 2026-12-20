@echo off
rem Double-click this file to set up the Design Agent on this PC.
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
echo.
pause
