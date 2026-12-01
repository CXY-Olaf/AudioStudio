@echo off
cd /d "%~dp0"
"..\backend\.venv\Scripts\python.exe" -B -u serve.py
pause
