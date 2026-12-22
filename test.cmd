@echo off
rem Run the automated tests. Double-click, or type "test" in a terminal here.
cd /d "%~dp0"
".venv\Scripts\python" -m pytest -q
pause
