# Keeps "claude remote-control" waiting in this folder, so a Claude Code session can be started from the phone
# (Claude app > Code) without logging in to the PC. Task "info-digest claude remote", at logon (2026-12-27).
# - claude gives up after about 10 minutes without network: this loop starts it again
# - new sessions use the normal permission settings (it asks on the phone before it does something)
# - stop it: Stop-ScheduledTask 'info-digest claude remote'
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads .ps1 as ANSI).
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$log = Join-Path $root '.local\logs\claude_remote.log'
$claude = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
function Log($m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m" | Out-File $log -Append -Encoding utf8 }
if ((Test-Path $log) -and (Get-Item $log).Length -gt 1MB) { Move-Item $log "$log.old" -Force }

while ($true) {
    Log 'start'
    & $claude remote-control --name 'info-digest' --spawn same-dir
    Log "exit $LASTEXITCODE"
    Start-Sleep -Seconds 60
}
