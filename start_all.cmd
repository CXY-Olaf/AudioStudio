@echo off
rem Start the backend (it serves the UI and API), wait for health, then open the studio.
start "Audio Studio Backend" /min cmd /c ""%~dp0backend\run_backend.cmd""
powershell -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; for($i=0;$i -lt 60;$i++){ try { $r=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5302/api/health' -TimeoutSec 2; if($r.StatusCode -eq 200){ exit 0 } } catch {}; Start-Sleep -Milliseconds 500 }; exit 1"
if errorlevel 1 (
    echo Backend failed to start. Run backend\run_backend.cmd to see the error.
    pause
    exit /b 1
)
start "" "http://127.0.0.1:5302"
