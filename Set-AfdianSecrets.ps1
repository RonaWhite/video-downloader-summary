param([switch]$Force, [switch]$PlanOnly, [string]$PlanId = '')

$ErrorActionPreference = 'Stop'
$taskRoot = 'E:\Codex产物\视频下载与总结器'
$secretDir = Join-Path $taskRoot 'secrets'
New-Item -ItemType Directory -Force -Path $secretDir | Out-Null

$userIdFile = Join-Path $secretDir 'afdian-user-id.txt'
$planIdFile = Join-Path $secretDir 'afdian-plan-id.txt'
$tokenFile = Join-Path $secretDir 'afdian-token.dpapi'

$haveUserId = -not $Force -and (Test-Path -LiteralPath $userIdFile)
$haveToken = -not $Force -and (Test-Path -LiteralPath $tokenFile)

Write-Host '爱发电配置向导' -ForegroundColor Cyan
Write-Host '- user_id 和 API Token：https://afdian.com/dashboard/dev'
Write-Host '- 赞助方案（plan_id）：https://afdian.com/setting/plan '
Write-Host '  还没成为创作者的话，先去 https://afdian.com/apply 开通'
Write-Host ''

$skipCredentials = $PlanOnly -or ($haveUserId -and $haveToken)
if ($skipCredentials) {
    $userId = if (Test-Path -LiteralPath $userIdFile) { (Get-Content -LiteralPath $userIdFile -Raw).Trim() } else { '' }
    if ($haveUserId -and $haveToken) {
        Write-Host '已保存过 user_id 与 API Token，这次只改方案 plan_id（要改凭据加 -Force）。' -ForegroundColor DarkGray
    }
}

if (-not $skipCredentials) {
    $userId = (Read-Host '粘贴爱发电 user_id（32 位十六进制）').Trim()
    if ($userId -notmatch '^[0-9a-fA-F]{32}$') {
        throw 'user_id 应该是 32 位十六进制，未保存。'
    }

    $secureToken = Read-Host '粘贴爱发电 API Token（输入不会显示）' -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
    try {
        $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    $token = ($token -as [string]).Trim()
    if ($token.Length -lt 16) {
        throw 'Token 长度异常，未保存。'
    }

    Set-Content -LiteralPath $userIdFile -Value $userId -Encoding ascii
    $token | ConvertTo-SecureString -AsPlainText -Force |
        ConvertFrom-SecureString |
        Set-Content -LiteralPath $tokenFile -Encoding ascii
    $token = $null
    [GC]::Collect()
}

$havePlan = -not $Force -and (Test-Path -LiteralPath $planIdFile)
if ($havePlan -and -not $PlanOnly) {
    $current = (Get-Content -LiteralPath $planIdFile -Raw).Trim()
    Write-Host "已保存方案 plan_id：$current（要改就直接输入新的，回车保留）" -ForegroundColor DarkGray
}

$prompt = if ($havePlan -and -not $PlanOnly) { '粘贴新的 plan_id（直接回车保留现有）' } else { '粘贴爱发电方案 plan_id（32 位十六进制）' }
$planInput = if ($PlanId) { $PlanId.Trim() } else { (Read-Host $prompt).Trim() }
if ($planInput) {
    if ($planInput -notmatch '^[0-9a-fA-F]{32}$') {
        throw 'plan_id 应该是 32 位十六进制，未保存。'
    }
    Set-Content -LiteralPath $planIdFile -Value $planInput -Encoding ascii
    $planId = $planInput
}
elseif (Test-Path -LiteralPath $planIdFile) {
    $planId = (Get-Content -LiteralPath $planIdFile -Raw).Trim()
}
else {
    throw '没有 plan_id，未保存。先在爱发电后台建一个赞助方案，再回来运行本脚本。'
}

Write-Host ''
Write-Host '已保存爱发电配置：' -ForegroundColor Green
Write-Host "  user_id  -> $userIdFile"
Write-Host "  plan_id  -> $planIdFile"
Write-Host "  API Token（DPAPI 加密）-> $tokenFile"

# 顺手用开放接口核对一次 plan_id 是否真实存在（失败只提示，不阻断）
if ($userId -and (Test-Path -LiteralPath $tokenFile)) {
    try {
        $rawToken = (Get-Content -LiteralPath $tokenFile -Raw).Trim() |
            ConvertTo-SecureString |
            ForEach-Object { [System.Net.NetworkCredential]::new('', $_).Password }
        $params = '{"plan_id":"' + $planId + '"}'
        $ts = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        $kv = $rawToken + 'params' + $params + 'ts' + $ts + 'user_id' + $userId
        $md5 = [System.Security.Cryptography.MD5]::Create()
        $hash = $md5.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($kv))
        $sign = -join ($hash | ForEach-Object { $_.ToString('x2') })
        $body = @{ user_id = $userId; params = $params; ts = $ts; sign = $sign } | ConvertTo-Json -Compress
        $resp = Invoke-RestMethod -Uri 'https://afdian.com/api/open/query-plan' -Method Post -ContentType 'application/json' -Body $body -TimeoutSec 15
        if ($resp.ec -eq 200) {
            $plan = $resp.data.plan
            Write-Host ''
            Write-Host ('核对通过：方案「{0}」，价格 {1} 元，状态 {2}' -f $plan.name, $plan.price, $plan.status) -ForegroundColor Green
        }
        else {
            Write-Host ''
            Write-Warning ('爱发电没有认出这个 plan_id（{0} / {1}），请回后台复制方案编号再试。' -f $resp.ec, $resp.em)
        }
        $rawToken = $null
    }
    catch {
        Write-Warning "没能在线核对 plan_id（不影响保存）：$($_.Exception.Message)"
    }
}

Write-Host ''
Write-Host '下一步：关闭旧窗口后运行 .\Start-ClipSave.ps1 -Port 8765'
Write-Host '启动后点「开通会员」，会跳到爱发电收银台；付完回到本站点「我已支付，刷新状态」。'
