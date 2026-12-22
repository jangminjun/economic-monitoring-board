@echo off
rem Start the dashboard. Double-click, or type "run" in a terminal here.
rem Keep this file ASCII-only: cmd mis-parses UTF-8 Korean text inside ( ) blocks.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [setup] Creating the Python environment. First run only, takes a few minutes.
    python -m venv .venv || goto :error
    ".venv\Scripts\python" -m pip install -q -r requirements.txt || goto :error
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [note] Created .env - put your Bank of Korea ECOS key after ECOS_API_KEY=
)

echo Starting the dashboard: http://localhost:8501
echo Press Ctrl+C in this window to stop it.
rem Open the browser a few seconds later, once the server is up.
start "" /b cmd /c "timeout /t 4 /nobreak >nul & start "" http://localhost:8501"
".venv\Scripts\streamlit" run app.py %*
goto :eof

:error
echo [error] Setup failed. See the messages above.
pause
