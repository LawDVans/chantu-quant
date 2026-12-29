@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || goto failed
if not exist "app.py" goto failed
if not exist ".local\venv\Scripts\python.exe" goto legacy
".local\venv\Scripts\python.exe" -E -s -B -X utf8 app.py
goto result
:legacy
if not exist ".local\ashare_lib\duckdb" goto failed
python -B -X utf8 app.py
:result
if errorlevel 1 goto failed
exit /b 0
:failed
echo 启动失败。请完整解压后双击「安装部署.bat」，部署完成再启动。
pause
exit /b 1

