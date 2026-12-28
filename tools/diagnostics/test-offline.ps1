param(
    [ValidateSet('0','1')] [string]$Sample='0'
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw "需要管理员权限，未更改防火墙。" }
$items = @('offline77692\Support64\HeroesSwitcher_x64.exe','offline77692\Versions\Base77692\HeroesOfTheStorm_x64.exe')
$names = @()
try {
    foreach ($item in $items) {
        $target = (Resolve-Path -LiteralPath $item).Path
        $name = 'ZPlayer-77692-' + [guid]::NewGuid().ToString('N')
        $names += $name
        New-NetFirewallRule -ErrorAction Stop -Name $name -DisplayName $name -Direction Outbound -Action Block -Profile Any -Enabled True -Program $target -RemoteAddress @('0.0.0.0-126.255.255.255','128.0.0.0-255.255.255.255','::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff') | Out-Null
        $rule = Get-NetFirewallRule -ErrorAction Stop -PolicyStore ActiveStore -Name $name
        if (-not $rule -or $rule.Enabled -ne "True" -or $rule.Action -ne "Block") {throw "临时隔离未生效，已停止启动。"}
        $rule | Format-Table Name,Enabled,Action
    }
    $params = @('-X','utf8','-u','tools/recovery/offline.py',"samples\$Sample.StormReplay")
    & '.\.venv\Scripts\python.exe' @params
    $code = $LASTEXITCODE
    foreach ($item in $items) {
        $path = (Resolve-Path -LiteralPath $item).Path
        Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($path)) -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $path } | Wait-Process
    }
} finally {
    foreach ($name in $names) {
        Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction Continue
        if (Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue) { Write-Warning $name }
        else { Write-Output "已确认临时规则不存在 $name" }
    }
}
exit $code

