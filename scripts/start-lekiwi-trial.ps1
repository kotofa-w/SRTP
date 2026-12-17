param(
    [ValidateRange(1, 600)][int]$Seconds = 30,
    [string]$RunDir,
    [switch]$NoPrompt,
    [string]$Distro = $env:SRTP_WSL_DISTRO,
    [ValidatePattern('^[a-z][a-z0-9_]{0,31}$')][string]$Tool = 'claw',
    [ValidatePattern('^[A-Za-z0-9_=-]*$')][string]$ToolSpec = ''
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($Distro)) { $Distro = 'Ubuntu-24.04' }
$trialId = 'trial-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 6)
if ([string]::IsNullOrWhiteSpace($RunDir)) {
    $runRoot = & wsl.exe -d $Distro --exec bash -c 'printf "%s" "${SRTP_LEKIWI_ROOT:-$HOME/projects/srtp-lekiwi}/runs"'
    if ($LASTEXITCODE -ne 0 -or -not $runRoot) { throw 'Cannot resolve the SRTP run directory in WSL.' }
    $RunDir = ($runRoot -join "`n").TrimEnd('/') + '/human-trials/' + $trialId
}
if (-not $RunDir.StartsWith('/') -or $RunDir -match '[\r\n\\]') {
    throw 'RunDir must be an absolute WSL path.'
}
$linuxScript = & wsl.exe -d $Distro --exec wslpath -a ((Join-Path $PSScriptRoot 'run-lekiwi.sh').Replace('\', '/'))
if ($LASTEXITCODE -ne 0 -or -not $linuxScript) {
    throw 'Cannot resolve the LeKiwi launch script inside WSL.'
}
$linuxScript = ($linuxScript -join "`n").Trim()
$Tool = $Tool.ToLowerInvariant()
Write-Host ('推物末端：' + $Tool)
Write-Host '推物试采：请在交互终端运行，并保持键盘焦点在终端。'
Write-Host 'W/S 前后，A/D 横移，Z/X 转向；空格停底盘，Q 保存退出。'
Write-Host '初态已摆好推物姿势，可先按住 W 接近并推动方块；默认速度 0.04 m/s。'
Write-Host ('记录目录：' + $runDir)
if (-not $NoPrompt) {
    Read-Host '按 Enter 开始；图形窗口打开后在本终端操作' | Out-Null
}
$toolArgs = @('--tool', $Tool)
if ($ToolSpec) { $toolArgs += @('--tool-spec', $ToolSpec) }
wsl.exe -d $Distro --exec bash $linuxScript teleop --scene push @toolArgs --input terminal --seconds $Seconds --output $RunDir --record "$RunDir/trajectory.npz"
if ($LASTEXITCODE -ne 0) { throw "Teleoperation exited with code $LASTEXITCODE; inspect any saved trajectory before retrying." }
Write-Host '采集结束。记录只标记键盘来源，需复核实际操作和任务结果。'
