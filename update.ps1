# Get the newest version from GitHub, and sync the profile (learning folder)
# with its private repository. Never touches .env, settings.json, library\ or
# temp\ (all in .gitignore).
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Ok($text)   { Write-Host "   OK: $text" -ForegroundColor Green }
function Warn($text) { Write-Host "   !! $text" -ForegroundColor Yellow }

if (-not (Test-Path (Join-Path $Root '.git'))) {
    Write-Host "This folder is not linked to GitHub yet. Run install.bat first." -ForegroundColor Yellow
    exit 1
}
# Until 22 Dec 2026 a failed profile link could save a "Learned on <PC>" commit in
# this CODE folder (only line endings changed), and every update after it failed.
# If that is all that differs from GitHub, set it aside in a backup branch.
function Repair-StrayCommits {
    git fetch -q origin main
    if ($LASTEXITCODE -ne 0) { return }
    $mine = @(git log --format='%ae|%s' FETCH_HEAD..HEAD)
    if ($mine.Count -eq 0) { return }
    if (@($mine | Where-Object { $_ -notlike 'design-agent@localhost|Learned on *' }).Count) { return }
    if (git status --porcelain --untracked-files=no) {
        Warn "files of the program were changed on this PC, so the update can't repair itself. Ask for help."
        return
    }
    $backup = 'backup-before-repair-' + (Get-Date -Format 'yyyy-MM-dd-HHmmss')
    git branch $backup
    if ($LASTEXITCODE -ne 0) { return }
    foreach ($key in 'core.autocrlf', 'user.name', 'user.email') { git config --local --unset $key }
    git reset -q --hard FETCH_HEAD
    if ($LASTEXITCODE -eq 0) { Ok "repaired an earlier failed profile link (the old state is kept in the branch $backup)" }
}

Write-Host "== Getting the newest version" -ForegroundColor Cyan
$before = git rev-parse HEAD
Repair-StrayCommits
git pull --ff-only origin main
$pulled = ($LASTEXITCODE -eq 0)
if (-not $pulled) {
    Warn "The simple way did not work (see above); trying the way that keeps changes made on this PC."
    py -3 dtf.py update
    $pulled = ((git rev-parse HEAD) -eq (git rev-parse FETCH_HEAD))
    if (-not $pulled) { Warn "Update failed. The code was not changed." }
}
$after = git rev-parse HEAD

if ($before -ne $after) {
    git log --oneline "$before..$after"
    Write-Host "== Python packages" -ForegroundColor Cyan
    py -3 -m pip install -r requirements.txt --quiet --disable-pip-version-check
}

# Read the sync script only now, so a newly pulled version is the one used.
Write-Host "== Profile" -ForegroundColor Cyan
. (Join-Path $Root 'agent\sync-learning.ps1')
Sync-Learning $Root

Write-Host ""
if ($before -eq $after) {
    if ($pulled) { Write-Host "   Code already up to date." -ForegroundColor Green }
} else {
    Write-Host "   Updated. Close Claude Desktop completely (also from the tray) and open it again" -ForegroundColor Green
    Write-Host "   so the Design Tools pick up the new version."
}
