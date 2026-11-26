@echo off
setlocal
if "%~1"=="" (
    pwsh -NoProfile -File "%~dp0start-studiod.ps1" -Localization Off -WorkspaceDir "%USERPROFILE%\mujoco_studio_default"
) else (
    pwsh -NoProfile -File "%~dp0start-studiod.ps1" -Localization Off %*
)
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
    echo [ERROR] Process exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
