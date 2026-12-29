@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0" || goto failed
if not exist "tools\deploy.py" goto incomplete
echo 正在检查缠图 2.1 的安装环境...
py -3 -I -B -X utf8 tools\deploy.py --check-python >nul 2>&1
if not errorlevel 1 goto launcher
python -I -B -X utf8 tools\deploy.py --check-python >nul 2>&1
if errorlevel 1 goto nopython
python -I -B -X utf8 tools\deploy.py
goto result
:launcher
py -3 -I -B -X utf8 tools\deploy.py
:result
if errorlevel 1 goto failed
echo.
echo 部署完成。请双击「启动缠图.cmd」。
pause
exit /b 0
:nopython
echo 未找到可用的标准版 Python 3.11 或更高版本。请安装 Windows x64 版，包含 pip 和 venv。
echo https://www.python.org/downloads/windows/
goto failed
:incomplete
echo 文件不完整。请先解压整个压缩包，再双击安装部署.bat。
:failed
echo 部署未完成。请根据上面的提示处理后，再双击安装部署.bat。
pause
exit /b 1
