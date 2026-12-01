@echo off
rem Start the UI with the mock TTS engine: no GPU, model weights or API key required.
rem The mock engine writes short tones, so the timeline, render and story-preview UI
rem can be explored end to end. Use start_all.cmd for real TTS inference.
set "STUDIO_ENGINE_MOCK=1"
echo Starting Audio Studio in mock mode...
call "%~dp0start_all.cmd"
