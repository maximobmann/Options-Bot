@echo off
rem Stops collecting. Everything collected so far is kept.
cd /d "%~dp0"
py -3.13 -m optionsbot.collector stop
echo.
pause
