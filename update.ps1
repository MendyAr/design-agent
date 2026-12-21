# Get the newest version from GitHub. Never touches .env, settings.json,
# learning\lessons.md, learning\history.md, library\ or temp\ (all in .gitignore).
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Test-Path (Join-Path $Root '.git'))) {
    Write-Host "This folder is not linked to GitHub yet. Run install.bat first." -ForegroundColor Yellow
    exit 1
}
Write-Host "== Getting the newest version" -ForegroundColor Cyan
$before = git rev-parse HEAD
git pull --ff-only origin main
if ($LASTEXITCODE -ne 0) {
    Write-Host "!! Update failed (see above). Nothing was changed." -ForegroundColor Yellow
    exit 1
}
$after = git rev-parse HEAD
if ($before -eq $after) { Write-Host "   Already up to date." -ForegroundColor Green; exit 0 }
git log --oneline "$before..$after"

Write-Host "== Python packages" -ForegroundColor Cyan
py -3 -m pip install -r requirements.txt --quiet --disable-pip-version-check
foreach ($n in 'lessons', 'history', 'profile') {
    $f = Join-Path $Root "learning\$n.md"
    if (-not (Test-Path $f)) { Copy-Item (Join-Path $Root "learning\$n.start.md") $f }
}
Write-Host ""
Write-Host "   Updated. Close Claude Desktop completely (also from the tray) and open it again" -ForegroundColor Green
Write-Host "   so the Design Tools pick up the new version."
