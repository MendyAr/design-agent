# A Windows task that looks for files sent to this PC once a minute, with no window and
# without Claude. Made by `dtf.py share setup`. Remove it with:
#   Unregister-ScheduledTask -TaskName 'Design Agent receive files'
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
# pyw = Python with no window.
$py = Get-Command pyw -ErrorAction SilentlyContinue
if (-not $py) { Write-Host "pyw was not found: install Python from python.org, then try again."; exit 1 }
$action = New-ScheduledTaskAction -Execute $py.Source -Argument "-3 `"$(Join-Path $Root 'dtf.py')`" share receive" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)
# IgnoreNew: while a big file is still coming down, the next looks are skipped.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
Register-ScheduledTask -TaskName 'Design Agent receive files' -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host "OK: this PC now looks for new files every minute."
