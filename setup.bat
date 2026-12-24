@echo off
rem Installs Benchmate into its own folder (.venv) and starts it. Safe to run again.
cd /d "%~dp0"
where py >nul 2>nul || (
    echo Python was not found. Install it from https://www.python.org/downloads/ and run this again.
    pause
    exit /b 1
)
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"name='pythonw.exe'\" | Where-Object { $_.CommandLine -like '*-m benchmate*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
if not exist .venv py -3 -m venv .venv || goto failed
echo Installing Benchmate. The first time takes a few minutes.
.venv\Scripts\python -m pip install --quiet --disable-pip-version-check -e . || goto failed
.venv\Scripts\python -m benchmate.local_ai || goto failed
powershell -NoProfile -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Programs') + '\Benchmate.lnk'); $s.TargetPath = '%CD%\.venv\Scripts\pythonw.exe'; $s.Arguments = '-m benchmate'; $s.Save()"
start "" .venv\Scripts\pythonw -m benchmate
exit /b 0

:failed
echo.
echo Setup did not finish. The error is above.
pause
exit /b 1
