@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
where py >nul 2>nul
if errorlevel 1 (python publish.py) else (py -3 publish.py)
pause
