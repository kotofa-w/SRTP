<#
.SYNOPSIS
  MuJoCo Studio Web 仿真服务一键启动脚本 (Windows PowerShell)
.DESCRIPTION
  启动 studiod 守护进程并在系统默认浏览器中打开实时 3D 仿真交互页面。
#>
param (
    [string]$WorkspaceDir = "",
    [int]$Port = 0,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# 确定工作空间目录
if (-not $WorkspaceDir) {
    $WorkspaceDir = Get-Location
}

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  启动 MuJoCo Studio Web 仿真服务..." -ForegroundColor Cyan
Write-Host "  工作空间 (Workspace): $WorkspaceDir" -ForegroundColor Gray
Write-Host "==========================================================" -ForegroundColor Cyan

# 查找具备 mujoco.studio 的 Python 解释器
$PythonCmd = "python"
$HasMujocoStudio = $false

# 检查当前环境
try {
    $check = & $PythonCmd -c "import mujoco.studio; print('OK')" 2>$null
    if ($check -match "OK") {
        $HasMujocoStudio = $true
    }
} catch {}

# 检查 ~/.venvs/mujoco-studio
if (-not $HasMujocoStudio) {
    $VenvPy = "$HOME\.venvs\mujoco-studio\Scripts\python.exe"
    if (Test-Path $VenvPy) {
        $PythonCmd = $VenvPy
        $HasMujocoStudio = $true
    }
}

if (-not $HasMujocoStudio) {
    Write-Host "[提示] 未检测到已安装 mujoco.studio (需要 MuJoCo 4.0.1+)。" -ForegroundColor Yellow
    Write-Host "正在使用 pip 安装/更新 MuJoCo (如需创建隔离环境，请先执行: python -m venv ~/.venvs/mujoco-studio)..." -ForegroundColor Yellow
    & pip install --upgrade "mujoco>=4.0.1"
}

$ArgsList = @(
    "$ScriptDir\studiod.py",
    "--workspace_dir=$WorkspaceDir"
)

if (-not $NoBrowser) {
    $ArgsList += "--open_browser"
}

if ($Port -gt 0) {
    $ArgsList += "--http_port=$Port"
}

Write-Host "正在启动守护进程..." -ForegroundColor Green
& $PythonCmd @ArgsList
