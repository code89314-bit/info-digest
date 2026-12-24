# Weekly series (Windows Task Scheduler: task "info-digest series", daily 14:00; it was 02:00 until 2026-11-22).
# Runs the Claude Code skill "/series-script auto" without a person at the keyboard:
#   Every day: the next episode of the current week; when that series is finished, prep of the next series in the
#   stock (config series.weeks, top first). Stock empty: it says so. (No Sunday-only prep since 2026-12-04.)
#   To start a prep right away: -Prompt "/series-script prep <title>".
# The skill writes .local\series\last_run.json; src\series_audio.py makes the NotebookLM audio of a new episode;
# src\series_notify.py posts the result to Discord.
# Output stays in .local\series\ (not committed). Nothing is published.
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads .ps1 as ANSI).
param([string]$Prompt = '/series-script auto')

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force (Join-Path $root '.local\logs') | Out-Null
$log = Join-Path $root ('.local\logs\series-' + (Get-Date -Format 'yyyyMMdd') + '.log')
function Log($m) { Add-Content $log ("[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) -Encoding UTF8 }

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }
$claude = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
if (-not (Test-Path $claude)) { $claude = 'claude' }
$env:Path += ";$env:APPDATA\Python\Python310\Scripts"   # notebooklm CLI
$env:PYTHONIOENCODING = 'utf-8'
[Console]::OutputEncoding = [Text.Encoding]::UTF8    # read claude's UTF-8 output as UTF-8 (the log was garbled on 2026-12-04)

$started = Get-Date -Format 'yyyy-MM-ddTHH:mm:ss'
Log "start: $Prompt"
# No one answers permission prompts at night, so the tools the skill needs are allowed up front.
# The skill itself says what it may touch (only .local\series\, no commit, no publish).
$tools = 'Skill Read Write Edit Glob Grep Bash PowerShell'
& $claude -p $Prompt --permission-mode acceptEdits --allowedTools $tools.Split(' ') --output-format text 2>&1 |
    ForEach-Object { Log $_ }
Log "claude exit: $LASTEXITCODE"

# Tell Discord first (2026-12-03): the result, and for a new episode the fact-check request with the facts card.
& $python (Join-Path $root 'src\series_notify.py') --started $started --log $log 2>&1 | ForEach-Object { Log $_ }

# A new episode script -> its NotebookLM audio (src\series_audio.py; 20-30 min; config series.audio). Added 2026-11-23.
# Then Whisper (CPU only) transcribes it and Claude checks it against the script (src\series_listen.py, 6-8 min; config
# series.audio_check, added 2026-12-24). It posts the audio and the findings, then stocks the note page on this PC (week folder, note\ep<n>.html) and posts it.
& $python (Join-Path $root 'src\series_audio.py') --started $started 2>&1 | ForEach-Object { Log $_ }
Log 'done'
