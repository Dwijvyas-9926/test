@echo off
rem Takes Benchmate off this laptop. It asks before deleting anything you may want to keep.
cd /d "%~dp0"
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"name='pythonw.exe' or name='python.exe'\" | Where-Object { $_.CommandLine -like '*-m benchmate*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
if not exist .venv\Scripts\python.exe (
    echo Benchmate is not installed in this folder.
    pause
    exit /b 1
)
.venv\Scripts\python -m benchmate.remove
rmdir /s /q .venv
pause
