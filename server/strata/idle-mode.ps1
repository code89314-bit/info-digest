# Free the GPU: stop Strata and leave nothing loaded (since 2026-12-24 Strata runs only while something needs it).
# Start it again with llm-mode.ps1 (the scheduled digests and the Discord bot do that by themselves).
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads .ps1 as ANSI).
#
# Called at the end of a scheduled digest (info-digest scripts\run_ai_digest.ps1) and by the Discord bot when nobody
# has talked for a while (src\gpu_mode.py release). Strata keeps running when
#   - another digest is running (llm_busy*.lock) or the bot is answering with it (strata_use*.lock)
#   - the next digest starts within -KeepMinutes (loading takes 2-3 minutes; not worth a stop and a start)
# comfy-mode.flag stays set while Strata is off: it stops the keepalive, and tells the next digest to start Strata.
#   -Own <path>: the caller's own lock, not counted     -Force: stop Strata whatever is running
#   -Luna: also stop Gemma, ComfyUI and Docker, as llm-mode.ps1 does (the bot gives back the GPU it borrowed)
param([string]$Own = '', [int]$KeepMinutes = 60, [switch]$Luna, [switch]$Force)

$strata = 'D:\Strata\terminal\current\bin\strata.cmd'
$flag   = 'D:\Strata\comfy-mode.flag'
$state  = 'D:\info-digest\.local\state'

# one switch at a time (llm-mode.ps1 takes the same lock); released when this process ends
$switch = $null
for ($i = 0; $i -lt 180 -and -not $switch; $i++) {
    try { $switch = [IO.File]::Open('D:\Strata\switch.lock', 'OpenOrCreate', 'ReadWrite', 'None') } catch { Start-Sleep -Seconds 5 }
}

Start-Transcript -Path 'D:\Strata\mode-switch.log' -Append | Out-Null

# The flag goes first: a digest that starts right now sees it and starts Strata again after this script.
$hadFlag = Test-Path $flag
if (-not $hadFlag) { Set-Content $flag (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') }

$why = ''
if (-not $Force) {
    $locks = @(Get-ChildItem $state -Filter 'llm_busy*.lock' -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -gt (Get-Date).AddHours(-4) }) +
             @(Get-ChildItem $state -Filter 'strata_use*.lock' -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -gt (Get-Date).AddHours(-2) }) |
             Where-Object { $_ -and $_.FullName -ne $Own }
    if ($locks) { $why = 'in use: ' + (($locks | ForEach-Object { $_.Name }) -join ', ') }
    elseif (-not $Luna) {
        $next = Get-ScheduledTask -TaskName 'info-digest *' -ErrorAction SilentlyContinue |
            Where-Object { $_.State -ne 'Disabled' -and $_.Actions[0].Arguments -match 'run_ai_digest' } |
            Get-ScheduledTaskInfo | Where-Object { $_.NextRunTime -gt (Get-Date) } | Sort-Object NextRunTime | Select-Object -First 1
        if ($next -and $next.NextRunTime -lt (Get-Date).AddMinutes($KeepMinutes)) { $why = "next: $($next.TaskName) at $($next.NextRunTime.ToString('HH:mm'))" }
    }
}
if ($why) {
    Write-Host "Strata stays up ($why)"
    if (-not $hadFlag) { Remove-Item $flag -ErrorAction SilentlyContinue }
    Stop-Transcript | Out-Null
    exit 0
}

Write-Host 'Stopping Strata ...'
& $strata launch --stop --preset 'Qwen36 32K'
if ($Luna) {
    Get-Process 'llama-server' -ErrorAction SilentlyContinue | Stop-Process -Force
    Remove-Item 'D:\Strata\luna-mode.flag' -ErrorAction SilentlyContinue
    if (Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue) {
        $running = docker ps -q
        if ($running) { docker stop $running | Out-Null }
        Get-Process 'Docker Desktop', 'com.docker.backend', 'com.docker.build' -ErrorAction SilentlyContinue | Stop-Process -Force
        wsl --shutdown
    }
}
Write-Host 'Nothing is loaded on the GPU now.'
Stop-Transcript | Out-Null
exit 0
