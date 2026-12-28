param([Parameter(Mandatory=$true)][int]$Builder,[Parameter(Mandatory=$true)][string]$Python)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
Set-Location -LiteralPath $root
if (!(Test-Path -LiteralPath 'runtime/dual-casc/assembled.json')) {
    $worker=Get-Process -Id $Builder -ErrorAction SilentlyContinue
    if ($worker) {
        if ($worker.Path -ne $Python) {throw '组装进程路径不匹配'}
        $worker.WaitForExit()
    }
}
if (!(Test-Path -LiteralPath 'runtime/dual-casc/assembled.json')) {throw '组装失败，请检查 runtime/jobs/dual-casc.err'}
& $Python -B -X utf8 tools/diagnostics/dual_test.py audit
exit $LASTEXITCODE
