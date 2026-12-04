param([string]$UserId = '')

$ErrorActionPreference = 'Stop'
$secretDir = 'E:\Codex产物\视频下载与总结器\secrets'

if (-not $UserId) {
    $file = Join-Path $secretDir 'afdian-user-id.txt'
    if (Test-Path -LiteralPath $file) {
        $UserId = (Get-Content -LiteralPath $file -Raw).Trim()
    }
}
if (-not $UserId) {
    throw '没有 user_id。先在爱发电开发者后台（https://afdian.com/dashboard/dev）拿到 user_id，或运行 .\Set-AfdianSecrets.ps1。'
}

Write-Host "查询爱发电账号 $UserId 的赞助方案…" -ForegroundColor Cyan

# 这是爱发电前端的公开接口，不需要 API Token，只读
$uri = "https://afdian.com/api/creator/get-plans?user_id=$UserId"
try {
    $resp = Invoke-RestMethod -Uri $uri -Method Get -TimeoutSec 20
}
catch {
    throw "查询失败：$($_.Exception.Message)"
}

if ($resp.ec -ne 200) {
    Write-Warning "爱发电返回：$($resp.ec) / $($resp.em)"
}

$plans = @($resp.data.list)
if ($resp.em -eq '用户不是创作者') {
    Write-Host ''
    Write-Warning '这个账号还不是创作者，所以还没有赞助方案。'
    Write-Host '先去开通创作者：https://afdian.com/apply' -ForegroundColor Yellow
    Write-Host '再设置赞助方案：https://afdian.com/setting/plan' -ForegroundColor Yellow
    return
}

if ($plans.Count -eq 0) {
    Write-Host ''
    Write-Warning '账号下还没有赞助方案。'
    Write-Host '新建方案：https://afdian.com/setting/plan' -ForegroundColor Yellow
    Write-Host '建议：名称「视频坞会员 30 天」、价格 14.99 元/月。'
    return
}

Write-Host ''
Write-Host ('共 {0} 个方案：' -f $plans.Count) -ForegroundColor Green
$i = 0
foreach ($plan in $plans) {
    $i++
    $state = switch ($plan.status) {
        1 { '已上架' }
        default { "状态 $($plan.status)" }
    }
    Write-Host ''
    Write-Host ("[{0}] {1}" -f $i, $plan.name) -ForegroundColor White
    Write-Host ("    plan_id : {0}" -f $plan.plan_id)
    Write-Host ("    价格    : {0} 元 / {1} 个月" -f $plan.price, $plan.pay_month)
    Write-Host ("    状态    : {0}" -f $state)
    Write-Host ("    收银台  : https://afdian.com/order/create?plan_id={0}&product_type=0" -f $plan.plan_id) -ForegroundColor DarkGray
}

Write-Host ''
$first = $plans[0]
Write-Host '把上面某个 plan_id 复制过去，运行：' -ForegroundColor Cyan
Write-Host ('  .\Set-AfdianSecrets.ps1        # 提示时粘贴 {0}' -f $first.plan_id)
Write-Host '然后运行 .\Start-ClipSave.ps1 -Port 8765 启动站点。'
