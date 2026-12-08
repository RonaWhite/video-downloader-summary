# 把「视频坞」的自动拉起装到当前用户下（不需要管理员）：
#   启动文件夹里的 VBS —— 登录 Windows 后立刻静默跑一次 Start-ClipSave-Boot.ps1
# 卸载：.\Install-ClipSave-Autostart.ps1 -Uninstall
#
# 为什么不用计划任务定期巡检：每次触发都会在桌面上闪一个控制台窗口，
# 用一个站点换来每 5 分钟一次的打扰，不值得（2026-12-08 用户反馈）。

param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$startupDir = [Environment]::GetFolderPath('Startup')
$vbsPath = Join-Path $startupDir 'ClipSave-Autostart.vbs'
$bootScript = Join-Path $root 'Start-ClipSave-Boot.ps1'
# 旧版本装过的巡检任务，卸载和重装时都顺手清掉。
$legacyTask = 'ClipSave-Watchdog'

function Remove-LegacyWatchdog {
    # 任务不存在时 schtasks 会往 stderr 写 ERROR，这里吞掉，别让它中断安装。
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & schtasks /delete /tn $legacyTask /f 1>$null 2>$null
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    if ($code -eq 0) { Write-Host "已移除旧的巡检计划任务：$legacyTask" }
}

if ($Uninstall) {
    if (Test-Path $vbsPath) {
        Remove-Item -Path $vbsPath -Force
        Write-Host "已移除开机自启：$vbsPath"
    } else {
        Write-Host '开机自启本来就没装。'
    }
    Remove-LegacyWatchdog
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

Remove-LegacyWatchdog

Write-Host "启动脚本：$bootScript"
Write-Host '查看运行状态与自启日志：.\Show-ClipSave-Status.ps1'
Write-Host '注意：只有登录 Windows 之后才会自动启动（账号密钥存在当前用户下，需要当前用户解密）。'
