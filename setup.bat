@echo off
rem Installs Benchmate into its own folder (.venv) and starts it. Safe to run again.
cd /d "%~dp0"
where py >nul 2>nul || (
    echo Python was not found. Install it from https://www.python.org/downloads/ and run this again.
    pause
    exit /b 1
)
if not exist .venv py -3 -m venv .venv || goto failed
.venv\Scripts\python -m pip install --quiet --disable-pip-version-check -e . || goto failed
start "" .venv\Scripts\pythonw -m benchmate
exit /b 0

:failed
echo.
echo Setup did not finish. The error is above.
pause
exit /b 1
