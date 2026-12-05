@echo off
REM Developer mode: API with auto-reload on :8000 and Vite dev server with hot reload on :5173
cd /d "%~dp0\.."
start "API" cmd /k backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000 --reload
cd frontend
start "" http://localhost:5173
npm run dev
