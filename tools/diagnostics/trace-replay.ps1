param([Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{32}$')][string]$Run)
# 仅采集短时文件事件，不以管理员身份启动游戏。
$ErrorActionPreference='Stop'
$name="ZPlayer-$Run"
$file=Join-Path $PSScriptRoot "$name.etl"
$logman=Join-Path $env:SystemRoot 'System32\logman.exe'
if (Test-Path -LiteralPath $file) { throw '跟踪文件已存在' }
& $logman start $name -p Microsoft-Windows-Kernel-File 0x1e0 5 -bs 128 -nb 32 256 -o $file -ets
if ($LASTEXITCODE) { throw '无法启动文件跟踪' }
try {
    Start-Sleep -Seconds 55
} finally {
    & $logman stop $name -ets
    if ($LASTEXITCODE) { throw '跟踪未正常停止' }
}

