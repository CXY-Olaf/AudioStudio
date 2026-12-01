@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -B -u -m uvicorn app.main:app --host 127.0.0.1 --port 5302
pause
