# 把「视频坞」的开机自启装进当前用户的启动文件夹（不需要管理员）。
# 卸载：.\Install-ClipSave-Autostart.ps1 -Uninstall

param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$startupDir = [Environment]::GetFolderPath('Startup')
$vbsPath = Join-Path $startupDir 'ClipSave-Autostart.vbs'
$bootScript = Join-Path $root 'Start-ClipSave-Boot.ps1'

if ($Uninstall) {
    if (Test-Path $vbsPath) {
        Remove-Item -Path $vbsPath -Force
        Write-Host "已移除开机自启：$vbsPath"
    } else {
        Write-Host '开机自启本来就没装。'
    }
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
Write-Host "启动脚本：$bootScript"
Write-Host '查看运行状态与自启日志：.\Show-ClipSave-Status.ps1'
Write-Host '注意：只有登录 Windows 之后才会自动启动（账号密钥存在当前用户下，需要当前用户解密）。'
