@echo off
rem Remove generated caches and build leftovers.
rem Usage: scripts\clean.cmd
rem        scripts\clean.cmd --all   also remove launcher\.venv (rebuilt by launcher\build_exe.cmd)
setlocal
cd /d "%~dp0.."

echo Cleaning generated caches...
rmdir /s /q ".pytest_cache" 2>nul
rmdir /s /q "tests\artifacts" 2>nul
if exist ".runtime\tmp" del /q ".runtime\tmp\*.cache" 2>nul
del /q "launcher\AudioStudio.spec" 2>nul
rmdir /s /q "launcher\build" 2>nul
rmdir /s /q "launcher\dist" 2>nul
for /d /r "backend\app" %%D in (__pycache__) do @if exist "%%D" rmdir /s /q "%%D"
for /d /r "tests" %%D in (__pycache__) do @if exist "%%D" rmdir /s /q "%%D"
if exist "launcher\__pycache__" rmdir /s /q "launcher\__pycache__"

if /i "%~1"=="--all" (
    echo Removing launcher build environment...
    rmdir /s /q "launcher\.venv" 2>nul
)

echo Done.
