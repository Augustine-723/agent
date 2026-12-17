@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python TestBoth.py) else (py -3 TestBoth.py)
pause
