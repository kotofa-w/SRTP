@echo off
setlocal
cd /d "%~dp0"
set "native=%~dp0..\work\desktop\.venv\Scripts\pythonw.exe"
if not exist "%native%" (
    echo Native environment not found. See docs\DEVELOPMENT.md or use the web launcher.
    pause
    exit /b 1
)
if not exist "%~dp0desktop_desk.py" (
    echo Native experiment desk not found: "%~dp0desktop_desk.py"
    pause
    exit /b 1
)
start "" "%native%" -B "%~dp0desktop_desk.py"
exit /b %errorlevel%
