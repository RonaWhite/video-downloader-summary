# 看一眼「视频坞」当前是否在跑；带 -Stop 就把后端和隧道都停掉（不动 DSH 自己的 cloudflared）。
#   .\Show-ClipSave-Status.ps1
#   .\Show-ClipSave-Status.ps1 -Stop

param(
    [int]$Port = 8765,
    [switch]$Stop,
    # 与 Start-ClipSave-Boot.ps1 的 -WorkDir 保持一致，换机器时一起改。
    [string]$WorkDir = 'E:\Codex产物\视频下载与总结器\work'
)

$ErrorActionPreference = 'Stop'
$workDir = $WorkDir

function Get-BackendProcess {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) { return $conn.OwningProcess }
    return $null
}

function Get-ClipSaveTunnelProcess {
    # 只认「tunnel run clipsave」；DSH 的 cloudflared 桥接（--url）不算。
    Get-CimInstance Win32_Process -Filter "Name = 'cloudflared.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -match 'tunnel\s+run\s+clipsave' }
}

$backend = Get-BackendProcess
$tunnel = Get-ClipSaveTunnelProcess

if ($Stop) {
    if ($backend) { Stop-Process -Id $backend -Force; Write-Host "已停止后端（PID $backend）" }
    foreach ($t in $tunnel) { Stop-Process -Id $t.ProcessId -Force; Write-Host "已停止隧道（PID $($t.ProcessId)）" }
    if (-not $backend -and -not $tunnel) { Write-Host '本来就没在跑。' }
    return
}

if ($backend) {
    Write-Host "后端：在跑（PID $backend，127.0.0.1:$Port）"
    try {
        $h = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 8
        Write-Host "健康检查：HTTP $($h.StatusCode)"
    } catch {
        Write-Host "健康检查：失败（$($_.Exception.Message)）"
    }
} else {
    Write-Host "后端：没在跑（127.0.0.1:$Port 无监听）"
}

if ($tunnel) {
    $pids = ($tunnel | ForEach-Object { $_.ProcessId }) -join ','
    Write-Host "隧道：在跑（PID $pids）"
} else {
    Write-Host '隧道：没在跑'
}

try {
    $r = Invoke-WebRequest -Uri 'https://shipinwu.top/api/health' -UseBasicParsing -TimeoutSec 12
    Write-Host "公网站点：HTTP $($r.StatusCode)"
} catch {
    Write-Host "公网站点：访问失败（$($_.Exception.Message)）"
}

$logPath = Join-Path $workDir 'boot.log'
if (Test-Path $logPath) {
    Write-Host ''
    Write-Host '最近的自启日志：'
    Get-Content $logPath -Tail 6
}
