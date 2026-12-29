# A Windows task that runs `dtf.py update` once a day in the background, outside
# every chat, so the user never waits for it. Loaded by sync-learning.ps1, so it is
# also set up by an older update.bat right after it pulled this version.
# Remove it with:  Unregister-ScheduledTask -TaskName 'Design Agent daily update'

function Register-DailyUpdate([string]$Root) {
    if (-not (Get-Command Register-ScheduledTask -ErrorAction SilentlyContinue)) { return }
    $name = 'Design Agent daily update'
    $about = 'Every day at 00:00'  # change it together with the time, so installed PCs take it
    try {
        $script = Join-Path $Root 'dtf.py'
        $old = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        if ($old -and (@($old.Actions)[0].Arguments -like "*$script*") -and ($old.Description -eq $about)) { return }
        # pyw = Python with no window.
        $py = Get-Command pyw -ErrorAction SilentlyContinue
        if (-not $py) { Warn "pyw was not found, so there is no daily update; use update.bat."; return }
        $action = New-ScheduledTaskAction -Execute $py.Source -Argument "-3 `"$script`" update" -WorkingDirectory $Root
        $trigger = New-ScheduledTaskTrigger -Daily -At '00:00'
        # PC off at midnight: it runs a few minutes after the PC is on again.
        $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
        Register-ScheduledTask -TaskName $name -Description $about -Action $action -Trigger $trigger -Settings $settings -Force -ErrorAction Stop | Out-Null
        Ok "updates itself once a day in the background"
    } catch { Warn "could not set up the daily update ($_). update.bat still works." }
}
