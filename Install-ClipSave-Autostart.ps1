# 把「视频坞」的自动拉起装到当前用户下（不需要管理员）：
#   1) 启动文件夹里的 VBS —— 登录 Windows 后立刻跑一次
#   2) 计划任务 ClipSave-Watchdog —— 每 5 分钟检查一次，挂了就拉回来
# 卸载：.\Install-ClipSave-Autostart.ps1 -Uninstall

param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$startupDir = [Environment]::GetFolderPath('Startup')
$vbsPath = Join-Path $startupDir 'ClipSave-Autostart.vbs'
$bootScript = Join-Path $root 'Start-ClipSave-Boot.ps1'
$taskName = 'ClipSave-Watchdog'

function Remove-Watchdog {
    & schtasks /delete /tn $taskName /f 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) { Write-Host "已移除计划任务：$taskName" }
}

if ($Uninstall) {
    if (Test-Path $vbsPath) {
        Remove-Item -Path $vbsPath -Force
        Write-Host "已移除开机自启：$vbsPath"
    } else {
        Write-Host '开机自启本来就没装。'
    }
    Remove-Watchdog
    return
}

if (-not (Test-Path $bootScript)) {
    throw "找不到 $bootScript，请在项目目录里运行这个脚本。"
}

# 用 VBS 拉起 PowerShell，能完全隐藏窗口；直接放 .ps1 会在登录后闪一个黑框。
# VBS 内容必须是纯 ASCII：Windows Script Host 读不了带 BOM 的中文注释。
$vbs = @"
' ClipSave autostart: silently run Start-ClipSave-Boot.ps1 after Windows logon
Set shell = CreateObject("WScript.Shell")
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""$bootScript""", 0, False
"@

# ASCII 编码：路径里不含中文，Script Host 解析最稳。
Set-Content -Path $vbsPath -Value $vbs -Encoding ASCII
Write-Host "已安装开机自启：$vbsPath"

# 看门狗：DSH 重启、误关终端、异常退出都会带走后端/隧道，靠它 5 分钟内自己回来。
# 用当前用户身份、登录后才跑，这样 DPAPI 才能解开 secrets\*.dpapi。
$action = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + $bootScript + '"'
& schtasks /create /tn $taskName /tr $action /sc minute /mo 5 /f 2>&1 | Out-Null
if ($LASTEXITCODE -eq 0) {
    Write-Host "已安装看门狗：计划任务 $taskName（每 5 分钟检查一次）"
} else {
    Write-Host '看门狗没装上（可能没有创建计划任务的权限），登录自启仍然有效。'
    Write-Host '可以手动补：schtasks /create /tn ClipSave-Watchdog /tr "powershell.exe -NoProfile -ExecutionPolicy Bypass -File <启动脚本>" /sc minute /mo 5 /f'
}

Write-Host "启动脚本：$bootScript"
Write-Host '查看运行状态与自启日志：.\Show-ClipSave-Status.ps1'
Write-Host '注意：只有登录 Windows 之后才会自动启动（账号密钥存在当前用户下，需要当前用户解密）。'
