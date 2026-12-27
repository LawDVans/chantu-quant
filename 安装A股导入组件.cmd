@echo off
cd /d "%~dp0"
python -B -m pip install --only-binary=:all: --disable-pip-version-check --no-deps --target ".local\ashare_lib" duckdb==2.0.1
if errorlevel 1 pause
