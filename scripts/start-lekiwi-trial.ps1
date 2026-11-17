param([ValidateRange(1, 600)][int]$Seconds = 30)

$ErrorActionPreference = 'Stop'
$trialId = 'trial-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 6)
$runDir = '/home/kotofa/projects/srtp-lekiwi/runs/human-trials/' + $trialId
Write-Host '推物试采：请在交互终端运行，并保持键盘焦点在终端。'
Write-Host 'W/S 前后，A/D 横移，Z/X 转向；空格停底盘，Q 保存退出。'
Write-Host '初态已摆好推物姿势，可先按住 W 接近并推动方块；默认速度 0.04 m/s。'
Write-Host ('记录目录：' + $runDir)
Read-Host '按 Enter 开始；图形窗口打开后在本终端操作' | Out-Null
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh teleop --scene push --input terminal --seconds $Seconds --output $runDir --record "$runDir/trajectory.npz"
if ($LASTEXITCODE -ne 0) { throw "Teleoperation exited with code $LASTEXITCODE; inspect any saved trajectory before retrying." }
Write-Host '采集结束。记录只标记键盘来源，需复核实际操作和任务结果。'
