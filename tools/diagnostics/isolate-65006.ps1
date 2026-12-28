# 仅在本次诊断期间阻断指定独立客户端，游戏由非提升进程启动。
param([Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{32}$')][string]$Run)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$base=Join-Path $root 'runtime\clients\65006'
$targets=@("$base\Support64\HeroesSwitcher_x64.exe","$base\Versions\Base65006\HeroesOfTheStorm_x64.exe")
$prefix=Join-Path $root "runtime\jobs\isolate-$Run"
$names=@()
function Write-IsolationState([string]$message) {
    Add-Content -LiteralPath "$prefix.log" -Value $message -Encoding UTF8
}
try {
    if ((Get-Service MpsSvc).Status -ne 'Running' -or (Get-NetFirewallProfile -PolicyStore ActiveStore | Where-Object {$_.Enabled -ne 'True'})){throw '系统未启用防火墙'}
    foreach ($path in $targets) {
        if (!(Test-Path -LiteralPath $path -PathType Leaf)){throw '程序不存在'}
        $name="ZPlayer-65006-$Run-$($names.Count)"
        $names+=$name
        New-NetFirewallRule -Name $name -DisplayName $name -Program $path -Direction Outbound -Profile Any -Action Block -Enabled True|Out-Null
        $rule=Get-NetFirewallRule -PolicyStore ActiveStore -Name $name
        if($rule.Enabled -ne 'True' -or $rule.Action -ne 'Block' -or ($rule|Get-NetFirewallApplicationFilter).Program -ne $path){throw '规则未生效'}
        Write-IsolationState "已验证阻断 $path"
    }
    Write-IsolationState '隔离就绪'
    $limit=(Get-Date).AddMinutes(10)
    while((Get-Date) -lt $limit -and !(Test-Path -LiteralPath "$prefix.stop")){Start-Sleep -Seconds 2}
} catch {
    Write-IsolationState $_.Exception.Message
} finally {
    foreach($name in $names){
        Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue|Remove-NetFirewallRule -ErrorAction Continue
        if(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue){Write-IsolationState "规则仍存在 $name"}
        else{Write-IsolationState "已确认规则已移除 $name"}
    }
}
