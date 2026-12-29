@echo off
rem Connect this computer to the private online storage (asks for the keys).
cd /d "%~dp0"
py -3 dtf.py share setup
pause
