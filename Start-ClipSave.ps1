param([int]$Port = 8765)
$ErrorActionPreference = 'Stop'
$taskRoot = 'E:\Codex产物\视频下载与总结器'
$env:CLIPSAVE_DATA_DIR = "$taskRoot\runtime"
$env:TEMP = "$taskRoot\work"
$env:TMP = $env:TEMP
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:CLIPSAVE_PORT = [string]$Port
New-Item -ItemType Directory -Force -Path $env:CLIPSAVE_DATA_DIR,$env:TEMP | Out-Null
# Optional secrets are encrypted for this Windows user, never plaintext .env files.
$protectedPath = "$taskRoot\secrets\deepseek.dpapi"
$previousKey = $env:DEEPSEEK_API_KEY
if (-not $env:DEEPSEEK_API_KEY -and (Test-Path -LiteralPath $protectedPath)) {
    $secureKey = (Get-Content -LiteralPath $protectedPath -Raw).Trim() | ConvertTo-SecureString
    $env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', $secureKey).Password
}

$stripeProtectedPath = "$taskRoot\secrets\stripe-secret.dpapi"
$previousStripeKey = $env:STRIPE_SECRET_KEY
if (-not $env:STRIPE_SECRET_KEY -and (Test-Path -LiteralPath $stripeProtectedPath)) {
    $secureStripe = (Get-Content -LiteralPath $stripeProtectedPath -Raw).Trim() | ConvertTo-SecureString
    $env:STRIPE_SECRET_KEY = [System.Net.NetworkCredential]::new('', $secureStripe).Password
}

$webhookProtectedPath = "$taskRoot\secrets\stripe-webhook.dpapi"
$previousWebhook = $env:STRIPE_WEBHOOK_SECRET
if (-not $env:STRIPE_WEBHOOK_SECRET -and (Test-Path -LiteralPath $webhookProtectedPath)) {
    $secureWebhook = (Get-Content -LiteralPath $webhookProtectedPath -Raw).Trim() | ConvertTo-SecureString
    $env:STRIPE_WEBHOOK_SECRET = [System.Net.NetworkCredential]::new('', $secureWebhook).Password
}

# 爱发电（国内收款）：三段配置齐全才会启用，缺一项就回落到 Stripe/本地演示。
$afdianUserIdPath = "$taskRoot\secrets\afdian-user-id.txt"
$afdianPlanIdPath = "$taskRoot\secrets\afdian-plan-id.txt"
$afdianTokenPath = "$taskRoot\secrets\afdian-token.dpapi"
$previousAfdian = @{
    AFDIAN_USER_ID = $env:AFDIAN_USER_ID
    AFDIAN_PLAN_ID = $env:AFDIAN_PLAN_ID
    AFDIAN_API_TOKEN = $env:AFDIAN_API_TOKEN
}
if (-not $env:AFDIAN_USER_ID -and (Test-Path -LiteralPath $afdianUserIdPath)) {
    $env:AFDIAN_USER_ID = (Get-Content -LiteralPath $afdianUserIdPath -Raw).Trim()
}
if (-not $env:AFDIAN_PLAN_ID -and (Test-Path -LiteralPath $afdianPlanIdPath)) {
    $env:AFDIAN_PLAN_ID = (Get-Content -LiteralPath $afdianPlanIdPath -Raw).Trim()
}
if (-not $env:AFDIAN_API_TOKEN -and (Test-Path -LiteralPath $afdianTokenPath)) {
    $secureAfdian = (Get-Content -LiteralPath $afdianTokenPath -Raw).Trim() | ConvertTo-SecureString
    $env:AFDIAN_API_TOKEN = [System.Net.NetworkCredential]::new('', $secureAfdian).Password
}
if ($env:AFDIAN_USER_ID -and $env:AFDIAN_PLAN_ID -and $env:AFDIAN_API_TOKEN) {
    Write-Host '支付通道：爱发电（国内微信/支付宝）'
} elseif ($env:STRIPE_SECRET_KEY) {
    Write-Host '支付通道：Stripe'
} else {
    Write-Host '支付通道：本地演示（未配置任何密钥）'
}

Push-Location "$PSScriptRoot\backend"
try { & "$PSScriptRoot\.venv\Scripts\python.exe" -B -m app.main }
finally {
    Pop-Location
    if ($previousKey) { $env:DEEPSEEK_API_KEY = $previousKey }
    else { Remove-Item Env:DEEPSEEK_API_KEY -ErrorAction SilentlyContinue }
    if ($previousStripeKey) { $env:STRIPE_SECRET_KEY = $previousStripeKey }
    else { Remove-Item Env:STRIPE_SECRET_KEY -ErrorAction SilentlyContinue }
    if ($previousWebhook) { $env:STRIPE_WEBHOOK_SECRET = $previousWebhook }
    else { Remove-Item Env:STRIPE_WEBHOOK_SECRET -ErrorAction SilentlyContinue }
    foreach ($name in 'AFDIAN_USER_ID', 'AFDIAN_PLAN_ID', 'AFDIAN_API_TOKEN') {
        if ($previousAfdian[$name]) { Set-Item "Env:$name" $previousAfdian[$name] }
        else { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
    }
}
