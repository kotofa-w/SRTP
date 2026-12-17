@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0experiment-desk.py" (
    echo SRTP experiment desk was not found: "%~dp0experiment-desk.py"
    pause
    exit /b 1
)
py -3.13 -c "import sys" >nul 2>&1
if not errorlevel 1 (
    py -3.13 "%~dp0experiment-desk.py"
    goto finished
)
python -c "import sys; raise SystemExit(sys.version_info[:2] != (3,13))" >nul 2>&1
if errorlevel 1 (
    echo Python 3.13 is required to start the SRTP experiment desk.
    pause
    exit /b 1
)
python "%~dp0experiment-desk.py"
:finished
set "deskExit=%errorlevel%"
if not "%deskExit%"=="0" (
    echo SRTP experiment desk exited with code %deskExit%.
    pause
)
exit /b %deskExit%
