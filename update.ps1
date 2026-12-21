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
Write-Host "== Getting the newest version" -ForegroundColor Cyan
$before = git rev-parse HEAD
git pull --ff-only origin main
$pulled = ($LASTEXITCODE -eq 0)
if (-not $pulled) { Warn "Update failed (see above). The code was not changed." }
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
