# Weekly series: publish one note article a day (Windows Task Scheduler: task "info-digest series publish",
# daily at the time in config.yaml series.publish.at; 12:00 as of 2026-11-29).
# src\series_publish_daily.py publishes the next unpublished episode of the week, adds it to the week's magazine
# and posts the result to Discord (config.yaml series.webhook_env). One article per run, nothing else.
# Since 2026-12-03: one series every 2 weeks, then one episode a day until it ends. Only episodes the user marked
# "OK" in Discord are published; no note drafts to check (the page is built from the PC copy and published at once).
# Turn it off with series.publish.enabled: false in config.yaml.
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads .ps1 as ANSI).
param([switch]$DryRun)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force (Join-Path $root '.local\logs') | Out-Null
$log = Join-Path $root ('.local\logs\series-publish-' + (Get-Date -Format 'yyyyMMdd') + '.log')
function Log($m) { Add-Content $log ("[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) -Encoding UTF8 }

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }
$env:PYTHONIOENCODING = 'utf-8'

Log 'start'
$a = @((Join-Path $root 'src\series_publish_daily.py'))
if ($DryRun) { $a += '--dry-run' }
& $python $a 2>&1 | ForEach-Object { Log $_ }
Log ("exit: " + $LASTEXITCODE)
