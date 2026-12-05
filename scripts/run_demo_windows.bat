@echo off
REM Runs the scripted end-to-end demo and writes the exports to demo_output\
cd /d "%~dp0\.."
backend\.venv\Scripts\python.exe scripts\run_demo.py
pause
