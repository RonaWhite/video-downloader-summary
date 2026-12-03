$ErrorActionPreference = 'Stop'
$taskRoot = 'E:\Codex产物\视频下载与总结器'
$env:TEMP = "$taskRoot\work"
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = "$taskRoot\pip-cache"
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
New-Item -ItemType Directory -Force -Path $env:TEMP,$env:PIP_CACHE_DIR | Out-Null
$alignmentPython = "$taskRoot\alignment-env\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $alignmentPython)) {
    & "$PSScriptRoot\.venv\Scripts\python.exe" -B -m venv "$taskRoot\alignment-env"
    if ($LASTEXITCODE) { throw '创建对齐环境失败' }
}
& $alignmentPython -m pip install -r "$PSScriptRoot\backend\alignment-requirements.lock"
if ($LASTEXITCODE) { throw '安装对齐依赖失败' }
& $alignmentPython -B "$PSScriptRoot\backend\prepare_alignment.py"
if ($LASTEXITCODE) { throw '准备对齐模型失败' }
