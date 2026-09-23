# Launch the 10M Salesforce DNS sweep DETACHED, so it survives the terminal,
# the Claude session, and anything else that would normally take its parent
# process down with it. A ~19h run has already been killed twice by session
# teardown; --resume plus a detached process is what makes it actually finish.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File run_sweep_10m.ps1
#   powershell -ExecutionPolicy Bypass -File run_sweep_10m.ps1 -Resume
#
# Check progress any time:
#   Get-Content $env:TEMP\sfdc_sweep_10m.log -Tail 5

param(
    [switch]$Resume,
    [int]$Workers = 80,
    [string]$Universe = "",
    [string]$Out = ""
)

$ErrorActionPreference = "Stop"

$scratch  = "C:\Users\TheMaskedGriffin\AppData\Local\Temp\claude\C--Users-TheMaskedGriffin\97f082f4-4765-455c-a508-1d298c4fcf37\scratchpad"
if (-not $Universe) { $Universe = Join-Path $scratch "universe_10m.txt" }
if (-not $Out)      { $Out      = Join-Path $scratch "sfdc_10m_hits.csv" }
$script   = "D:\Download1\Downloads\sfdc_detect.py"
$log      = Join-Path $env:TEMP "sfdc_sweep_10m.log"

if (-not (Test-Path $Universe)) { throw "universe not found: $Universe" }
if (-not (Test-Path $script))   { throw "detector not found: $script" }

$argList = @("-u", "`"$script`"", "--file", "`"$Universe`"", "--out", "`"$Out`"",
             "--workers", $Workers, "--no-cnames")
if ($Resume) { $argList += "--resume" }

# -WindowStyle Hidden + no -Wait => fully detached; the child keeps running
# after this shell (and its parent) exits.
$p = Start-Process -FilePath "python" -ArgumentList $argList `
        -RedirectStandardError $log -RedirectStandardOutput "$log.out" `
        -WindowStyle Hidden -PassThru

$p.Id | Out-File -Encoding ascii (Join-Path $scratch "sweep_10m.pid")

Write-Host "launched detached  pid=$($p.Id)"
Write-Host "  universe : $Universe"
Write-Host "  output   : $Out"
Write-Host "  progress : $log"
Write-Host "  resume   : powershell -ExecutionPolicy Bypass -File run_sweep_10m.ps1 -Resume"
