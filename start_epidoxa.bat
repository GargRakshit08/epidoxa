@echo off
cd /d "%~dp0"
set HTTP_PROXY=
set HTTPS_PROXY=
echo Starting EPIDOXA Market Intelligence Console on http://localhost:8000 and http://127.0.0.1:8000 ...
start "" cmd /c "timeout /t 5 /nobreak >nul && start http://localhost:8000"
python -m epidoxa.api
pause
