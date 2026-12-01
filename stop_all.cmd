@echo off
rem Graceful backend shutdown (stops workers), then clear anything still on the ports.
rem Uses the URL recorded by the launcher (it may have picked a free port), then 5302.
rem 5301 is kept in the cleanup list for servers left by older versions.
powershell -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; $u=$null; try { $u=(Get-Content '%~dp0.runtime\desktop-runtime.json' -Raw | ConvertFrom-Json).url } catch {}; foreach ($t in @($u,'http://127.0.0.1:5302')) { if ($t) { try { Invoke-WebRequest -UseBasicParsing -Method Post -Uri ($t + '/api/shutdown') -TimeoutSec 5 | Out-Null } catch {} } }"
powershell -NoProfile -Command "$c=Get-NetTCPConnection -LocalPort 5301,5302 -State Listen -ErrorAction SilentlyContinue; $c | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
echo Stopped.
