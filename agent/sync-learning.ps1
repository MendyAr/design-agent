# The learning folder (profile, lessons, history, costs) is personal: it is never in
# this public repository. `dtf.py sync-learning` keeps it the same on every PC through
# the private storage. This file only starts that; install.ps1 and update.ps1 load it.
# (An update.ps1 from before this version loads it by this name too: keep both names.)

. (Join-Path $PSScriptRoot 'daily-update.ps1')

function Copy-LearningStart([string]$Root) {
    $L = Join-Path $Root 'learning'
    New-Item -ItemType Directory -Force -Path $L | Out-Null
    foreach ($n in 'lessons', 'history', 'profile') {
        $f = Join-Path $L "$n.md"
        if (-not (Test-Path $f)) { Copy-Item (Join-Path (Join-Path (Join-Path $Root 'agent') 'start') "$n.md") $f }
    }
}

function Sync-Learning([string]$Root, [switch]$Setup) {
    Register-DailyUpdate $Root
    Copy-LearningStart $Root
    py -3 (Join-Path $Root 'dtf.py') sync-learning
}
