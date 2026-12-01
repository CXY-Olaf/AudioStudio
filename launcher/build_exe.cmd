@echo off
rem Build AudioStudio.exe. Recreates the launcher build venv when missing.
setlocal
cd /d "%~dp0"
set "BUILD_PY=.venv\Scripts\python.exe"
if not exist "%BUILD_PY%" (
    echo Creating launcher build environment...
    if defined AUDIOSTUDIO_PYTHON (
        "%AUDIOSTUDIO_PYTHON%" -m venv .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 (
        echo Python 3.10+ was not found. Install it, add it to PATH,
        echo or set AUDIOSTUDIO_PYTHON to the python.exe path.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check pyinstaller pillow
)
if not exist "icon.ico" ".venv\Scripts\python.exe" -B make_icon.py
".venv\Scripts\python.exe" -B -m PyInstaller --onefile --noconsole --clean --noconfirm ^
    --name AudioStudio --icon icon.ico app.py
if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)
copy /y "dist\AudioStudio.exe" "%~dp0..\AudioStudio.exe" >nul
rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul
echo Built: %~dp0..\AudioStudio.exe
pause
