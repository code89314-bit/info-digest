# Register every scheduled task this PC runs (Windows Task Scheduler), for a rebuild from scratch.
# Run once in a normal (not administrator) PowerShell:
#   powershell -NoProfile -ExecutionPolicy Bypass -File D:\info-digest\scripts\register_tasks.ps1
# A task that already exists is replaced with these settings. Paths assume the layout in README.md
# (D:\info-digest, D:\Strata, D:\searxng). -Only 'name' registers one task.
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads .ps1 as ANSI).
param([string]$Only = '')

$digest = 'D:\info-digest\scripts\run_ai_digest.ps1'

# Not "Ps": that is a built-in alias of Get-Process, and an alias wins over a function of the same name.
function New-PsAction($file, $more) {
    New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$file`" $more").Trim()
}
function Add($name, $action, $trigger, $limit) {
    if ($Only -and $Only -ne $name) { return }
    # limit 0 = no time limit (the resident programs: Strata keepalive, SearXNG, Discord bot)
    $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit $limit -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $p = @{ TaskName = $name; Action = $action; Settings = $s; Force = $true }
    if ($trigger) { $p.Trigger = $trigger }
    Register-ScheduledTask @p | Out-Null
    Write-Host "registered: $name"
}
$h3 = New-TimeSpan -Hours 3
$h4 = New-TimeSpan -Hours 4
$none = New-TimeSpan -Seconds 0
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

# ---- resident at logon ----
Add 'Strata AutoStart'  (New-PsAction 'D:\Strata\scripts\strata-autostart.ps1' '') $logon $none
Add 'SearXNG'           (New-PsAction 'D:\searxng\local\run.ps1' '') $logon $none
Add 'info-digest qa bot' (New-PsAction 'D:\info-digest\scripts\run_qa_bot.ps1' '') $logon $none
# Claude Code waits for the phone (Claude app > Code), 2026-12-27
Add 'info-digest claude remote' (New-PsAction 'D:\info-digest\scripts\run_remote.ps1' '') $logon $none

# ---- run by hand or remotely (schtasks /run /tn StrataComfyMode) ----
Add 'StrataComfyMode' (New-PsAction 'D:\Strata\scripts\comfy-mode.ps1' '') $null (New-TimeSpan -Minutes 30)
Add 'StrataLLMMode'   (New-PsAction 'D:\Strata\scripts\llm-mode.ps1' '') $null (New-TimeSpan -Minutes 30)

# ---- morning digests (Strata answers one request at a time; they queue up) ----
Add 'info-digest AI'        (New-PsAction $digest '') (New-ScheduledTaskTrigger -Daily -At '05:30') $h4
Add 'info-digest AI global' (New-PsAction $digest '-Section ai_global') (New-ScheduledTaskTrigger -Daily -At '05:35') $h4
# learn starts at 04:00 so its NotebookLM audio is done early; it waits and posts to Discord at learn.post_at (05:50)
Add 'info-digest learn'     (New-PsAction $digest '-Module learn -Section learn') (New-ScheduledTaskTrigger -Daily -At '04:00') $h4
Add 'info-digest onco'      (New-PsAction $digest '-Module onco_news -Section onco') (New-ScheduledTaskTrigger -Daily -At '06:00') $h4
# news is split (2026-11-22): built at 03:00 (after the user's PC time 21:00-01:00), posted at 06:40 with the stock
# section (US close is in by 06:00, 05:00 in summer). The user reads it at 07:00.
Add 'info-digest news prepare' (New-PsAction $digest '-Section news -Phase prepare') (New-ScheduledTaskTrigger -Daily -At '03:00') $h4
Add 'info-digest news'      (New-PsAction $digest '-Section news -Phase post') (New-ScheduledTaskTrigger -Daily -At '06:40') $h4

# ---- weekly series: Claude Code skill /series-script auto (Mon-Sat that day's episode, Sun prep of the next week) ----
# 14:00: the NotebookLM chat used at 04:00/06:00 is back by then, and what this uses is back by 19:00 (no GPU, no Strata)
Add 'info-digest series'    (New-PsAction 'D:\info-digest\scripts\run_series.ps1' '') (New-ScheduledTaskTrigger -Daily -At '14:00') $h3

# ---- weekly series: publish one article a day (2026-11-29). Settings: config.yaml series.publish ----
Add 'info-digest series publish' (New-PsAction 'D:\info-digest\scripts\run_series_publish.ps1' '') (New-ScheduledTaskTrigger -Daily -At '12:00') $h3

# ---- note drafts ----
Add 'info-digest note'       (New-PsAction $digest '-Module note_weekly -Section note_weekly') (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Saturday -At '07:00') $h3
# Mon (medical) / Wed / Fri (hospital drugs): note_hoken.py picks the edition by weekday (config note_hoken.editions, 2026-12-02)
Add 'info-digest note hoken' (New-PsAction $digest '-Module note_hoken -Section note_hoken') (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Wednesday,Friday -At '08:00') $h3

# ---- backup for when the PC breaks (2026-12-12): password-protected .7z to the external SSD (F) and Google Drive (H) ----
# Wednesday 10:00: the user is at work, no GPU, no Strata. Settings: config.yaml backup; password: .env BACKUP_PASSWORD
Add 'info-digest backup' (New-PsAction 'D:\info-digest\scripts\run_backup.ps1' '') (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Wednesday -At '10:00') (New-TimeSpan -Hours 2)

# ---- may the PC go to sleep? every 10 minutes, record only (2026-12-27; src\pc_sleep.py, config.yaml pc_sleep) ----
# pythonw.exe: no window, so nothing flashes on the screen
Add 'info-digest pc sleep' (New-ScheduledTaskAction -Execute 'D:\info-digest\.venv\Scripts\pythonw.exe' -Argument '"D:\info-digest\src\pc_sleep.py"' -WorkingDirectory 'D:\info-digest') (New-ScheduledTaskTrigger -Once -At '00:05' -RepetitionInterval (New-TimeSpan -Minutes 10)) (New-TimeSpan -Minutes 5)

# ---- GPU fell off the PCIe bus: restart the PC when it is not in use, every 5 minutes (2026-12-27; src\gpu_watch.py, config.yaml gpu_watch) ----
Add 'info-digest gpu watch' (New-ScheduledTaskAction -Execute 'D:\info-digest\.venv\Scripts\pythonw.exe' -Argument '"D:\info-digest\src\gpu_watch.py"' -WorkingDirectory 'D:\info-digest') (New-ScheduledTaskTrigger -Once -At '00:02' -RepetitionInterval (New-TimeSpan -Minutes 5)) (New-TimeSpan -Minutes 10)
