# Weekly backup for when the PC breaks (Windows Task Scheduler: task "info-digest backup").
# src\backup.py packs what is not in Git (config.yaml backup.include) into a password-protected .7z
# (password: BACKUP_PASSWORD in .env) on Google Drive (backup.dest) and keeps the newest backup.keep files.
# No GPU, no Strata. Result goes to Discord (backup.webhook_env).
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads .ps1 as ANSI).
param([switch]$List)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force (Join-Path $root '.local\logs') | Out-Null
$log = Join-Path $root ('.local\logs\backup-' + (Get-Date -Format 'yyyyMMdd') + '.log')
function Log($m) { Add-Content $log ("[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) -Encoding UTF8 }

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }
$env:PYTHONIOENCODING = 'utf-8'

Log 'start'
$a = @((Join-Path $root 'src\backup.py'))
if ($List) { $a += '--list' }
& $python $a 2>&1 | ForEach-Object { Log $_ }
Log ("exit: " + $LASTEXITCODE)
exit $LASTEXITCODE
