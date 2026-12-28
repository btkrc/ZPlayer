param(
    [Parameter(Mandatory=$true)][string]$Trace,
    [Parameter(Mandatory=$true)][int[]]$ProcessIds
)
# 只输出选定进程的相关文件名、读取偏移和请求结果。
$ErrorActionPreference='Stop'
$filter=($ProcessIds | ForEach-Object {"Execution[@ProcessID=$_]"}) -join ' or '
$query=[System.Diagnostics.Eventing.Reader.EventLogQuery]::new(
    (Resolve-Path -LiteralPath $Trace).Path,
    [System.Diagnostics.Eventing.Reader.PathType]::FilePath,
    "*[System[($filter) and (EventID=12 or EventID=14 or EventID=15 or EventID=24)]]")
$reader=[System.Diagnostics.Eventing.Reader.EventLogReader]::new($query)
$files=@{}
$requests=@{}
$rows=[Collections.Generic.List[object]]::new()
$seen=@{}
try {
    while ($null -ne ($e=$reader.ReadEvent())) {
        try {
            $id=$e.ProcessId
            $seen["$id/$($e.Id)"]++
            $a=$e.Properties
            if ($e.Id -eq 24) {
                $irp=[string]$a[0].Value
                if ($requests.ContainsKey($irp)) {
                    $requests[$irp].Status='0x{0:X8}' -f $a[2].Value
                    $requests.Remove($irp)
                }
                continue
            }
            $read=$e.Id -eq 15
            $obj=[string]$a[(1+[int]$read+[int]($e.Version -eq 0))].Value
            if ($e.Id -eq 14) { $files.Remove($obj); continue }
            $irp=[string]$a[[int]$read].Value
            $requests.Remove($irp)
            if (!$read) {
                $files.Remove($obj)
                $path=[string]$a[6].Value
                if ($path -match '(?i)TempReadReplayP[0-9]+|\.StormReplay$|\.s2m\w$|\\Battle.net\\index$|Variables\.txt$|\.build\.info$|\\config\\\w\w\\\w\w\\\w{32}$|\.product\.db$|ReleaseManifest\.xml$|HeroesOfTheStorm_x64\.exe$|\\sites(\\|$)') {
                    $files[$obj]=($path.TrimEnd([char]92) -split '\\')[-1]
                }
            }
            if (!$files.ContainsKey($obj)) { continue }
            $row=[pscustomobject]@{
                Time=$e.TimeCreated.ToString('HH:mm:ss.fff')
                Process=$id
                File=$files[$obj]
                Action=if ($read) {'读取'} else {'打开'}
                Offset=if ($read) {$a[0].Value} else {$null}
                Size=if ($read) {$a[5].Value} else {$null}
                Status='未知'
            }
            $rows.Add($row)
            $requests[$irp]=$row
        } finally { $e.Dispose() }
    }
} finally { $reader.Dispose() }
Write-Host ('进程和事件计数 '+($seen | ConvertTo-Json -Compress))
$rows


