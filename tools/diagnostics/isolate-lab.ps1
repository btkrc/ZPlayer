# 此脚本只控制两条本次实验规则，游戏由普通权限的独立进程启动。
param([Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{32}$')][string]$Run)
$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..\..\lab77692')).Path
$programs=@("$root\Support64\HeroesSwitcher_x64.exe","$root\Versions\Base77692\HeroesOfTheStorm_x64.exe")
$names=@()
$stop=Join-Path (Resolve-Path (Join-Path $PSScriptRoot '..\..')) "stop-$Run"
try {
    if ((Get-Service MpsSvc).Status -ne 'Running') {throw '系统防火墙服务未运行'}
    if (Get-NetFirewallProfile -PolicyStore ActiveStore | Where-Object {$_.Enabled -ne 'True'}) {throw '存在未启用防火墙的配置文件'}
    foreach ($path in $programs) {
        if (!(Test-Path -LiteralPath $path -PathType Leaf)) {throw '测试程序不存在'}
        $name="ZPlayer-Lab-$Run-$($names.Count)"
        $names+=$name
        New-NetFirewallRule -Name $name -DisplayName $name -Program $path -Direction Outbound -Profile Any -Action Block -Enabled True | Out-Null
        $r=Get-NetFirewallRule -PolicyStore ActiveStore -Name $name
        if ($r.Enabled -ne 'True' -or $r.Action -ne 'Block' -or ($r | Get-NetFirewallApplicationFilter).Program -ne $path) {throw '阻断规则未生效'}
    }
    Write-Output '已验证实验目录的两条出站阻断规则'
    $limit=(Get-Date).AddMinutes(60)
    while ((Get-Date) -lt $limit -and !(Test-Path -LiteralPath $stop)) {Start-Sleep 2}
    while (Get-Process -Name HeroesSwitcher_x64,HeroesOfTheStorm_x64 -ErrorAction SilentlyContinue | Where-Object {$_.Path -in $programs}) {Start-Sleep 3}
} finally {
    foreach ($name in $names) {
        Remove-NetFirewallRule -Name $name -ErrorAction Continue
        if (Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue) {throw "规则仍存在 $name"}
    }
}
