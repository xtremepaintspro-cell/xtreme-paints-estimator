@echo off
REM Starts Xtreme Paints Estimator at http://127.0.0.1:8000 (close this window to stop it)
cd /d "%~dp0\.."
if not exist backend\.venv\Scripts\python.exe (
  echo Run setup first:  powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
  pause
  exit /b 1
)
start "" http://127.0.0.1:8000
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
pause
