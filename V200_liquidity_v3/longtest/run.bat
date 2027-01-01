@echo off
setlocal
cd /d "%~dp0"
set "ft=%USERPROFILE%\Downloads\freqtrade-stable\freqtrade-stable"
set "py=%ft%\.bt\scripts\python.exe"
set OMP_NUM_THREADS=2
set OPENBLAS_NUM_THREADS=1
set "PYTHONPATH=%CD%\..\ft_compare\old;%ft%"
"%py%" prepare.py || exit /b 1
set "PYTHONPATH=%ft%"
"%py%" check.py || exit /b 1
if not exist extra_marks.csv "%py%" marks.py
"%py%" costs.py || exit /b 1
"%py%" risk.py || exit /b 1
"%py%" verify.py
