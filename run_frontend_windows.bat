@echo off
cd /d "%~dp0frontend"
py -3.12 -m http.server 8000
pause
