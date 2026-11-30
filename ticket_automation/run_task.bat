@echo off
REM Run from this script's folder so Task Scheduler does not depend on its
REM configured "Start in" directory. Prefer a virtual environment beside the
REM project, then the parent-folder environment used by this workspace.
setlocal
cd /d "%~dp0"

if exist "venv\Scripts\python.exe" (
    set "PYTHON=venv\Scripts\python.exe"
) else if exist "..\venv\Scripts\python.exe" (
    set "PYTHON=..\venv\Scripts\python.exe"
) else (
    set "PYTHON=python"
)

"%PYTHON%" main.py >> "logs\task_scheduler_output.log" 2>&1
endlocal
