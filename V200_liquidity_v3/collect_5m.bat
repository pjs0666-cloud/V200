@echo off
cd /d "%~dp0"
python collect.py --top 100 --days 30 --bar 5m
pause
