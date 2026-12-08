# 登录 Windows 后自动把「视频坞」拉起来：后端 127.0.0.1:8765 + Cloudflare 隧道。
# 由启动文件夹里的 ClipSave-Autostart.vbs 调用，也可以手动运行。
# 幂等：已经在跑的部分一律跳过，不会起第二份。

param(
    [int]$Port = 8765,
    [string]$PublicHosts = 'shipinwu.top,www.shipinwu.top',
    [int]$WaitNetworkSeconds = 180,
    # 本机默认把运行数据放在仓库之外；换机器时用 -WorkDir 指到自己的目录。
    [string]$WorkDir = 'E:\Codex产物\视频下载与总结器\work',
    # cloudflared.exe 与 config.yml 所在目录，换机器时用 -CloudflaredDir 覆盖。
    [string]$CloudflaredDir = 'E:\DSH\tools\cloudflared'
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$workDir = $WorkDir
$logPath = Join-Path $workDir 'boot.log'
$cloudflaredDir = $CloudflaredDir
$cloudflaredExe = Join-Path $cloudflaredDir 'cloudflared.exe'
$cloudflaredConfig = Join-Path $cloudflaredDir 'config.yml'
$backendLog = Join-Path $workDir 'backend-pub.log'
$backendErrLog = Join-Path $workDir 'backend-pub-err.log'
$tunnelLog = Join-Path $workDir 'cloudflared-boot.log'
$tunnelErrLog = Join-Path $workDir 'cloudflared-boot-err.log'

if (-not (Test-Path $workDir)) { New-Item -ItemType Directory -Force -Path $workDir | Out-Null }

# 登录触发和 5 分钟看门狗可能同时进来；抢不到锁就直接退，避免起两份后端。
$bootMutex = New-Object System.Threading.Mutex($false, 'Local\ClipSaveBoot')
if (-not $bootMutex.WaitOne(0)) { exit 0 }

function Write-BootLog([string]$Message) {
    $line = '{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    Add-Content -Path $logPath -Value $line -Encoding UTF8
}

function Test-PortListening([int]$TargetPort) {
    $conn = Get-NetTCPConnection -LocalPort $TargetPort -State Listen -ErrorAction SilentlyContinue
    return [bool]$conn
}

function Get-ClipSaveTunnelProcess {
    # 只认「tunnel run clipsave」这一条命令行；DSH 自己的 cloudflared 桥接（--url）不在其中。
    Get-CimInstance Win32_Process -Filter "Name = 'cloudflared.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -match 'tunnel\s+run\s+clipsave' }
}

function Wait-Network {
    $deadline = (Get-Date).AddSeconds($WaitNetworkSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $tcp = New-Object System.Net.Sockets.TcpClient
            $async = $tcp.BeginConnect('1.1.1.1', 443, $null, $null)
            if ($async.AsyncWaitHandle.WaitOne(3000) -and $tcp.Connected) {
                $tcp.Close()
                return $true
            }
            $tcp.Close()
        } catch {
            # 还没连上网，等下一轮
        }
        Start-Sleep -Seconds 5
    }
    return $false
}

Write-BootLog '开机自启：开始检查'

if (-not (Wait-Network)) {
    Write-BootLog "开机自启：等网络超过 $WaitNetworkSeconds 秒，仍然照常启动（隧道会自己重试）"
}

# 1) 后端
if (Test-PortListening $Port) {
    Write-BootLog "开机自启：127.0.0.1:$Port 已经在监听，跳过后端"
} else {
    Write-BootLog "开机自启：启动后端 127.0.0.1:$Port"
    $backendArgs = @(
        '-NoProfile',
        '-ExecutionPolicy', 'Bypass',
        '-File', (Join-Path $root 'Start-ClipSave-Public.ps1'),
        '-Port', $Port,
        '-PublicHosts', $PublicHosts
    )
    Start-Process -FilePath 'powershell.exe' -ArgumentList $backendArgs `
        -RedirectStandardOutput $backendLog -RedirectStandardError $backendErrLog `
        -WindowStyle Hidden | Out-Null

    $deadline = (Get-Date).AddSeconds(180)
    while ((Get-Date) -lt $deadline) {
        if (Test-PortListening $Port) { break }
        Start-Sleep -Seconds 2
    }
    if (Test-PortListening $Port) {
        Write-BootLog '开机自启：后端已就绪'
    } else {
        Write-BootLog '开机自启：后端 180 秒内没起来，请看 backend-pub-err.log'
    }
}

# 2) Cloudflare 隧道
$tunnel = Get-ClipSaveTunnelProcess
if ($tunnel) {
    $pids = ($tunnel | ForEach-Object { $_.ProcessId }) -join ','
    Write-BootLog "开机自启：隧道已在运行（PID $pids），跳过"
} elseif (-not (Test-Path $cloudflaredExe)) {
    Write-BootLog "开机自启：找不到 $cloudflaredExe，隧道未启动"
} else {
    Write-BootLog '开机自启：启动 Cloudflare 隧道 clipsave'
    Start-Process -FilePath $cloudflaredExe -ArgumentList @(
        '--config', $cloudflaredConfig, 'tunnel', 'run', 'clipsave'
    ) -RedirectStandardOutput $tunnelLog -RedirectStandardError $tunnelErrLog `
        -WindowStyle Hidden | Out-Null
}

Write-BootLog '开机自启：检查结束'
