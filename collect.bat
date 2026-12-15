@echo off
rem Starts collecting data in the background. You can close this window afterwards.
cd /d "%~dp0"
start "" pyw -3.13 -m optionsbot.collector run
timeout /t 4 /nobreak >nul
py -3.13 -m optionsbot.collector status
echo.
pause
