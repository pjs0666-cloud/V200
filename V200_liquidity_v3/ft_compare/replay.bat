@echo off
cd /d "%~dp0"
setlocal
set "ft=%USERPROFILE%\Downloads\freqtrade-stable\freqtrade-stable"
set "py=%ft%\.bt\scripts\python.exe"
set OMP_NUM_THREADS=2
set "PYTHONPATH=%CD%\old;%ft%;%CD%\.."
"%py%" prepare.py || exit /b 1
set "PYTHONPATH=%ft%;%CD%\.."
"%py%" check.py || exit /b 1
"%py%" report.py || exit /b 1
