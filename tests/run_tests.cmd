@echo off
rem Unified test entry. Default: fast tests (no GPU). With --slow: adds real engine smoke tests.
rem Test data lives in tests\artifacts and is removed after a successful run.
cd /d "%~dp0.."
if "%~1"=="--slow" (
    "backend\.venv\Scripts\python.exe" -B -m pytest tests -v
) else (
    "backend\.venv\Scripts\python.exe" -B -m pytest tests -v -m "not slow"
)
if not errorlevel 1 (
    rmdir /s /q "tests\artifacts" 2>nul
    echo Test artifacts cleaned.
) else (
    echo Tests failed. Artifacts kept in tests\artifacts for inspection.
)
pause
