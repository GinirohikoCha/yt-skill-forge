@echo off
setlocal
cd /d "%~dp0"
start "Youtube Skill Workspace" python -m youtube_skill_builder web --output-dir output --config config/model.json
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:8000/"
