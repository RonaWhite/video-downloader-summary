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
# The optional secret is encrypted for this Windows user, never a plaintext .env file.
$protectedPath = "$taskRoot\secrets\deepseek.dpapi"
$previousKey = $env:DEEPSEEK_API_KEY
if (-not $env:DEEPSEEK_API_KEY -and (Test-Path -LiteralPath $protectedPath)) {
    $secureKey = (Get-Content -LiteralPath $protectedPath -Raw).Trim() | ConvertTo-SecureString
    $env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new('', $secureKey).Password
}
Push-Location "$PSScriptRoot\backend"
try { & "$PSScriptRoot\.venv\Scripts\python.exe" -B -m app.main }
finally {
    Pop-Location
    if ($previousKey) { $env:DEEPSEEK_API_KEY = $previousKey }
    else { Remove-Item Env:DEEPSEEK_API_KEY -ErrorAction SilentlyContinue }
}
