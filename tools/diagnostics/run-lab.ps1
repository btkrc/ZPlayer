param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{32}$')][string]$Run,
    [ValidateSet('base','host','host-min','host-version','old-root')][string]$ProfileName='base',
    [switch]$Restart,
    [ValidateSet('0','1')][string]$Sample='0',
    [ValidateSet('plain','offline','direct','direct-offline','reopen')][string]$Mode='plain'
)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
$programs=@((Get-Item lab77692\Support64\HeroesSwitcher_x64.exe),(Get-Item lab77692\Versions\Base77692\HeroesOfTheStorm_x64.exe))
$expected=@('607572B9ECADC899A17239751D5FEE70944CFFD7E055762461B11DCB7F9D0673','E2E2AB4F935ADE70961FC32E2424D630C7A9638661827688F80E50CA57390D87')
function Confirm-LabIsolation {
    if ((Get-Service MpsSvc).Status -ne 'Running' -or (Test-Path "stop-$Run")) {throw '隔离不可用'}
    $fw=New-Object -ComObject HNetCfg.FwPolicy2
    foreach($network in 1,2,4){if(!$fw.FirewallEnabled($network)){throw '防火墙配置异常'}}
    for($i=0;$i -lt 2;$i++){
        $rule=$fw.Rules.Item("ZPlayer-Lab-$Run-$i")
        if(!$rule.Enabled -or $rule.Action -ne 0 -or $rule.Direction -ne 2 -or $rule.ApplicationName -ne $programs[$i].FullName -or ($rule.Profiles -band 7) -ne 7 -or $rule.RemoteAddresses -ne '*'){throw '未确认出站阻断'}
    }
}
Confirm-LabIsolation
for($i=0;$i -lt 2;$i++){
    if((Get-FileHash -LiteralPath $programs[$i].FullName).Hash -ne $expected[$i]){throw '程序与已验签副本不一致'}
}
if ($Restart) {
    $current=Get-Process -Name HeroesOfTheStorm_x64 -ErrorAction SilentlyContinue | Where-Object {$_.Path -eq $programs[1].FullName}
    if ($current) {
        if (!$current.CloseMainWindow() -or !$current.WaitForExit(15000)) {throw '原实验窗口尚未正常关闭'}
    }
}
if ($Mode -ne 'reopen') {
    & '.\.venv\Scripts\python.exe' -B -X utf8 "$PSScriptRoot\lab.py" $ProfileName
    if($LASTEXITCODE){throw '准备失败'}
} elseif (!(Get-Process HeroesOfTheStorm_x64 -ErrorAction SilentlyContinue | Where-Object {$_.Path -eq $programs[1].FullName})) {throw '未找到实验客户端'}
$info=(Get-ChildItem lab77692\runs -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
$replay=Get-Item "samples\$Sample.StormReplay"
$copy=Join-Path $info "$Sample.StormReplay"
if (!(Test-Path -LiteralPath $copy)){Copy-Item -LiteralPath $replay.FullName -Destination $copy}
if ((Get-FileHash -LiteralPath $copy).Hash -ne (Get-FileHash -LiteralPath $replay.FullName).Hash){throw '录像副本不符'}
$target=$programs[[int]($Mode -like 'direct*')]
$params='"'+$copy+'"'
if ($Mode -like '*offline'){$params+=' -offline'}
Confirm-LabIsolation
$start=Get-Date
$p=Start-Process -FilePath $target.FullName -ArgumentList $params -WorkingDirectory $target.DirectoryName -PassThru
Start-Sleep 4
$game=Get-CimInstance Win32_Process -Filter "Name='HeroesOfTheStorm_x64.exe'" | Where-Object ExecutablePath -eq $programs[1].FullName
$log=[ordered]@{time=$start.ToString('s');mode=$Mode;sample=$Sample;launch=$p.Id;engine=$game.ProcessId;command=$game.CommandLine;blocked=$true}
$log|ConvertTo-Json | Tee-Object -FilePath (Join-Path $info "$Mode-$Sample.json")
if($p.HasExited){Write-Host '启动程序退出码' $p.ExitCode}


