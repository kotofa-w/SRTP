@echo off
setlocal
cd /d "%~dp0"
set "native=%~dp0..\work\desktop\.venv\Scripts\pythonw.exe"
if not exist "%native%" (
    echo Native environment not found. Run scripts\setup-desktop.ps1 from PowerShell. See docs\INSTALL.md.
    pause
    exit /b 1
)
if not exist "%~dp0desktop_desk.py" (
    echo Native experiment desk not found: "%~dp0desktop_desk.py"
    pause
    exit /b 1
)
set "tool=claw"
if "%~1"=="" goto launch
if /i not "%~1"=="--push-tool" goto usage
if not "%~3"=="" goto usage
if /i "%~2"=="claw" goto launch
if /i "%~2"=="plate" goto plate
if /i not "%~2"=="compliant" goto usage
set "tool=compliant"
goto launch
:plate
set "tool=plate"
:launch
start "" "%native%" -B "%~dp0desktop_desk.py" --push-tool %tool%
exit /b %errorlevel%
:usage
echo Usage: "%~nx0" [--push-tool claw^|plate^|compliant]
exit /b 2
