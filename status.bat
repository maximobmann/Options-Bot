@echo off
rem Shows whether it is running and what it has collected.
cd /d "%~dp0"
py -3.13 -m optionsbot.collector status
echo.
pause
