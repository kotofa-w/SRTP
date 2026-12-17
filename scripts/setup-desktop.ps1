param(
    [string]$Distro = $env:SRTP_WSL_DISTRO,
    [switch]$SkipLinux
)
$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($Distro)) { $Distro = 'Ubuntu-24.04' }
$project = Split-Path -Parent $PSScriptRoot
if (-not $SkipLinux) {
    $setupFile = (Join-Path $PSScriptRoot 'setup-lekiwi.sh').Replace('\', '/')
    $linuxPath = & wsl.exe -d $Distro --exec wslpath -a $setupFile
    if ($LASTEXITCODE -ne 0 -or -not $linuxPath) {
        throw 'Cannot resolve this checkout in WSL. Run wsl --list --verbose and see docs/INSTALL.md.'
    }
    & wsl.exe -d $Distro --exec bash (($linuxPath -join "`n").Trim())
    if ($LASTEXITCODE -ne 0) { throw 'LeKiwi physics setup failed inside WSL.' }
}
$venv = Join-Path $project 'work\desktop\.venv'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $python -PathType Leaf)) {
    & py -3.13 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Install Windows Python 3.13 x64 and its py launcher first.' }
}
& $python -m pip install -r (Join-Path $PSScriptRoot 'requirements-desktop.txt')
if ($LASTEXITCODE -ne 0) { throw 'Windows workbench dependencies failed to install.' }
& $python -c 'import mujoco; import PySide6.QtWidgets; import psutil; print(mujoco.__version__)'
if ($LASTEXITCODE -ne 0) { throw 'Windows dependency import check failed.' }
Write-Host 'Windows dependencies ready. See docs/INSTALL.md for the first launch and smoke test.'
if ($Distro -ne 'Ubuntu-24.04') { Write-Host 'Set SRTP_WSL_DISTRO to your selected distribution before launching.' }
