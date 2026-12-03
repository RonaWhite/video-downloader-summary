param([string]$BaseUrl = 'http://127.0.0.1:8766')
$ErrorActionPreference='Stop'
$reportRoot='E:\Codex产物\视频下载与总结器\reports'
$testRoot='E:\Codex产物\视频下载与总结器\work\test-'+[guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Force -Path $testRoot,$reportRoot | Out-Null
$env:TEMP=$testRoot
$env:TMP=$testRoot
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONIOENCODING='utf-8'
$env:npm_config_cache='E:\Codex产物\视频下载与总结器\npm-cache'
$env:CLIPSAVE_BASE=$BaseUrl
Push-Location "$PSScriptRoot\backend"
try {
    & "$PSScriptRoot\.venv\Scripts\python.exe" -B -m pytest tests -q -o addopts= -p no:cacheprovider --basetemp "$testRoot\pytest" 2>&1 | Tee-Object "$reportRoot\backend-tests.log"
    if($LASTEXITCODE){throw '后端测试失败'}
} finally {Pop-Location}
Push-Location "$PSScriptRoot\frontend"
try {
    foreach($target in @('typecheck','test','build','e2e')) {
        & npm run $target 2>&1 | Tee-Object "$reportRoot\frontend-$target.log"
        if($LASTEXITCODE){throw "前端 $target 失败"}
    }
} finally {Pop-Location}
