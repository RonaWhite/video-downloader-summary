param(
    [ValidateSet('test', 'live')]
    [string]$Mode = 'test',
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$taskRoot = 'E:\Codex产物\视频下载与总结器'
$secretDir = Join-Path $taskRoot 'secrets'
New-Item -ItemType Directory -Force -Path $secretDir | Out-Null

if ($Mode -eq 'live' -and -not $Force) {
    Write-Host '警告：你将保存正式收款密钥（sk_live_...），这会真实扣款。' -ForegroundColor Yellow
    $confirm = Read-Host '确认请输入 LIVE'
    if ($confirm -cne 'LIVE') {
        Write-Host '已取消，没有保存任何内容。'
        exit 1
    }
}

$label = if ($Mode -eq 'test') { '测试' } else { '正式' }
Write-Host "请粘贴 Stripe $label Secret key（输入内容不会显示，也不会写入命令历史）："
$secureKey = Read-Host -AsSecureString

$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
    $plainKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
$plainKey = ($plainKey -as [string]).Trim()

if ($Mode -eq 'test' -and -not $plainKey.StartsWith('sk_test_')) {
    throw '这不是 sk_test_ 开头的测试密钥，未保存。'
}
if ($Mode -eq 'live' -and -not $plainKey.StartsWith('sk_live_')) {
    throw '这不是 sk_live_ 开头的正式密钥，未保存。'
}
if ($plainKey.Length -lt 20) {
    throw '密钥长度异常，未保存。'
}

ConvertFrom-SecureString -SecureString $secureKey |
    Set-Content -LiteralPath (Join-Path $secretDir 'stripe-secret.dpapi') -Encoding ascii
Set-Content -LiteralPath (Join-Path $secretDir 'stripe-mode.txt') -Value $Mode -Encoding ascii

$plainKey = $null
[GC]::Collect()

Write-Host "已用当前 Windows 用户的 DPAPI 加密保存 $label密钥。" -ForegroundColor Green
Write-Host "位置：$secretDir\stripe-secret.dpapi"

$secureWebhookInput = Read-Host '可选：粘贴 webhook signing secret（whsec_...，输入不会显示；直接回车跳过并保留旧值）' -AsSecureString
$webhookBstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureWebhookInput)
try {
    $webhook = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($webhookBstr)
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($webhookBstr)
}
$webhook = ($webhook -as [string]).Trim()
if ($webhook) {
    if (-not $webhook.StartsWith('whsec_')) {
        throw '这不是 whsec_ 开头的 webhook 密钥，未保存。'
    }
    ConvertFrom-SecureString -SecureString $secureWebhookInput |
        Set-Content -LiteralPath (Join-Path $secretDir 'stripe-webhook.dpapi') -Encoding ascii
    Write-Host '已保存 webhook 签名密钥。' -ForegroundColor Green
}

Write-Host ''
Write-Host '下一步：在同一个 PowerShell 窗口运行 .\Start-ClipSave.ps1 -Port 8766'
Write-Host '启动后打开 http://127.0.0.1:8766 ，登录后点「开通会员」应跳到 Stripe 收银台。'
