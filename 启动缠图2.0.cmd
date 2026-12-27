@echo off
cd /d "%~dp0"
python -B -X utf8 app.py --port 8766 --lab
if errorlevel 1 pause
