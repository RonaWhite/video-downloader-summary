param(
    [int]$Port = 8765,
    [string]$PublicHosts = 'shipinwu.cn,www.shipinwu.cn',
    [switch]$AllowMailbox
)
$ErrorActionPreference = 'Stop'

# 公网试用模式：家里电脑 + Cloudflare Tunnel（或任意反向代理）对外提供 HTTPS。
# 与本地模式的区别只有三项环境变量，其余全部复用 Start-ClipSave.ps1。
if (-not $PublicHosts.Trim()) {
    throw '必须提供 -PublicHosts，例如 -PublicHosts shipinwu.cn,www.shipinwu.cn'
}

$env:CLIPSAVE_AUTH_DEVELOPMENT_MODE = '0'
$env:CLIPSAVE_PUBLIC_HOSTS = $PublicHosts.Trim()
# 只有确认 8765 端口仅本机可达（Tunnel/Nginx 反代）时才可信任代理头。
$env:CLIPSAVE_TRUST_PROXY_HEADERS = '1'

if (-not $env:CLIPSAVE_ANONYMOUS_JOB_LIMIT) { $env:CLIPSAVE_ANONYMOUS_JOB_LIMIT = '2' }
if (-not $env:CLIPSAVE_ANONYMOUS_ANALYSIS_LIMIT) { $env:CLIPSAVE_ANONYMOUS_ANALYSIS_LIMIT = '4' }

Write-Host '模式：公网试用（站内信箱关闭，无邮箱验证与找回密码）'
Write-Host "允许的主机：$($env:CLIPSAVE_PUBLIC_HOSTS)"
if ($AllowMailbox) {
    Write-Host '警告：-AllowMailbox 只用于本机联调，会把站内信箱暴露给所有访问者。' -ForegroundColor Yellow
    $env:CLIPSAVE_AUTH_DEVELOPMENT_MODE = '1'
}

& "$PSScriptRoot\Start-ClipSave.ps1" -Port $Port
