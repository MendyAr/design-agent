# Design Agent one-click setup for Windows. Started by install.bat.
# Safe to run again: it never overwrites .env, settings.json or learning files.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$RepoUrl = 'https://github.com/MendyAr/design-agent.git'

function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Ok($text)   { Write-Host "   OK: $text" -ForegroundColor Green }
function Warn($text) { Write-Host "   !! $text" -ForegroundColor Yellow }

function Find-Py {
    $cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $guess = Join-Path $env:LOCALAPPDATA 'Programs\Python\Launcher\py.exe'
    if (Test-Path $guess) { return $guess }
    $guess = Join-Path $env:WINDIR 'py.exe'
    if (Test-Path $guess) { return $guess }
    return $null
}

# 1. Python (the extension starts the tools with "py -3")
Step "Python"
$py = Find-Py
if (-not $py) {
    Warn "Python not found. Installing it with winget..."
    try {
        winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    } catch { Warn "winget failed: $_" }
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $py = Find-Py
}
if (-not $py) {
    Warn "Python is still missing. Install it from https://www.python.org/downloads/ (tick 'Add to PATH'), then run install.bat again."
    exit 1
}
& $py -3 --version
Ok "Python found ($py)"

# 2. Python packages
Step "Python packages (a few minutes the first time)"
& $py -3 -m pip install --upgrade pip --quiet --disable-pip-version-check
& $py -3 -m pip install -r requirements.txt --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Warn "pip failed; see the messages above."; exit 1 }
Ok "packages installed"

# 3. fal key (.env, never uploaded to GitHub)
Step "fal key"
$envFile = Join-Path $Root '.env'
$hasKey = (Test-Path $envFile) -and ((Get-Content $envFile -Raw) -match 'FAL_KEY=\S+')
if ($hasKey) {
    Ok ".env already has a key (kept as is)"
} else {
    Write-Host "   Paste the fal API key (from fal.ai/dashboard/keys) and press Enter."
    Write-Host "   Leave empty to skip and add it later in the .env file."
    $secure = Read-Host "   fal key" -AsSecureString
    $key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    if ($key.Trim()) {
        Set-Content -Path $envFile -Value ("FAL_KEY=" + $key.Trim()) -Encoding ASCII
        Ok "key saved in .env"
    } else {
        if (-not (Test-Path $envFile)) { Copy-Item (Join-Path $Root '.env.example') $envFile }
        Warn "no key yet: put it after FAL_KEY= in $envFile"
    }
}
# Optional second key (BILLING preset) so `dtf.py costs` can read real charges.
$hasBilling = (Test-Path $envFile) -and ((Get-Content $envFile -Raw) -match 'FAL_BILLING_KEY=\S+')
if ($hasBilling) {
    Ok ".env already has a billing key (kept as is)"
} else {
    Write-Host "   Optional: paste a fal key made with the BILLING preset (shows what each design really cost)."
    Write-Host "   Leave empty to skip; costs are then estimates only."
    $secureB = Read-Host "   fal billing key" -AsSecureString
    $bkey = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureB))
    if ($bkey.Trim()) {
        Add-Content -Path $envFile -Value ("FAL_BILLING_KEY=" + $bkey.Trim()) -Encoding ASCII
        Ok "billing key saved in .env"
    }
}

# 4. settings.json: where finished designs go (chosen here, once)
Step "Folder for finished designs"
$settingsFile = Join-Path $Root 'settings.json'
if (Test-Path $settingsFile) {
    Ok "settings.json already exists (kept as is)"
} else {
    $downloads = $null
    try {
        $downloads = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders').'{374DE290-123F-4565-9164-39C4925E467B}'
        $downloads = [Environment]::ExpandEnvironmentVariables($downloads)
    } catch { }
    if (-not $downloads) { $downloads = Join-Path $env:USERPROFILE 'Downloads' }
    $projectReady = Join-Path $Root 'ready'
    Write-Host "   Where should finished designs be saved?"
    Write-Host "     1 = this PC's Downloads folder ($downloads)"
    Write-Host "     2 = a 'ready' folder inside this Design Agent folder ($projectReady)"
    Write-Host "     or paste any other folder path."
    $answer = (Read-Host "   Choice [1]").Trim().Trim('"')
    if ($answer -eq '' -or $answer -eq '1') { $ready = $downloads }
    elseif ($answer -eq '2') { $ready = $projectReady }
    else { $ready = $answer }
    New-Item -ItemType Directory -Force -Path $ready | Out-Null
    $json = [ordered]@{ ready_dir = $ready; downloads_dir = $downloads } | ConvertTo-Json
    [IO.File]::WriteAllText($settingsFile, $json, (New-Object Text.UTF8Encoding $false))
    Ok "finished designs will go to $ready"
}

# 5. Temporary folder and learning files (both stay on this PC, never on GitHub)
foreach ($d in 'temp\received', 'library') {
    New-Item -ItemType Directory -Force -Path (Join-Path $Root $d) | Out-Null
}
foreach ($n in 'lessons', 'history', 'profile') {
    $f = Join-Path $Root "learning\$n.md"
    if (-not (Test-Path $f)) { Copy-Item (Join-Path $Root "learning\$n.start.md") $f }
}
Ok "learning files ready (existing ones kept)"

# 6. Git, so update.bat can fetch new versions later
Step "Updates from GitHub"
$git = Get-Command git -ErrorAction SilentlyContinue
if (-not $git) {
    Warn "Git not found. Installing it with winget..."
    try {
        winget install -e --id Git.Git --accept-package-agreements --accept-source-agreements
    } catch { Warn "winget failed: $_" }
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $git = Get-Command git -ErrorAction SilentlyContinue
}
if (-not $git) {
    Warn "Git is missing, so update.bat won't work. Install it from https://git-scm.com and run install.bat again."
} elseif (Test-Path (Join-Path $Root '.git')) {
    git ls-remote -q origin main *> $null
    if ($LASTEXITCODE -eq 0) {
        Ok "already linked to GitHub"
    } else {
        Warn "GitHub refused the saved key (expired?). Paste a new read-only key:"
        $secure = Read-Host "   GitHub key" -AsSecureString
        $token = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)).Trim()
        if ($token) {
            git remote set-url origin ($RepoUrl -replace '^https://', "https://git:$token@")
            git config credential.helper ''
            Ok "new key saved"
        }
    }
} else {
    Write-Host "   Linking this folder to GitHub."
    Write-Host "   GitHub key: just press Enter (the repository is public)."
    Write-Host "   Only if it is private, paste a read-only key (agent\SETUP.md, Only if needed)."
    $secure = Read-Host "   GitHub key" -AsSecureString
    $token = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)).Trim()
    # The key is kept only in this PC's .git\config, never uploaded.
    $url = if ($token) { $RepoUrl -replace '^https://', "https://git:$token@" } else { $RepoUrl }
    git init -q -b main
    git remote add origin $url
    if ($token) { git config credential.helper '' }
    git fetch -q origin main
    if ($LASTEXITCODE -eq 0) {
        # Files in .gitignore (.env, settings.json, learning, library, temp) are not touched.
        git checkout -q -f -B main --track origin/main
        Ok "linked; run update.bat to get new versions"
    } else {
        Warn "could not reach GitHub; run install.bat again later to link it."
        Remove-Item -Recurse -Force (Join-Path $Root '.git')
    }
}

# 7. Self-check
Step "Check"
& $py -3 -c "import numpy, PIL, cv2, fal_client, mcp, ddgs, yt_dlp; print('   imports ok')"
& $py -3 dtf.py fal-status

# 8. Claude Desktop extension
Step "Claude Desktop extension (Design Tools)"
Set-Clipboard -Value $Root
Write-Host "   The folder path is copied to the clipboard:"
Write-Host "   $Root" -ForegroundColor White
Write-Host "   In Claude Desktop: Settings > Desktop app > Extensions 'Manage' (or Settings > Extensions),"
Write-Host "   drag extension\design-tools.mcpb (the window that just opened) onto that page, Install,"
Write-Host "   then paste the path above as 'Design Agent folder'."
Write-Host "   Status must show Running. Then set every Design Tools tool to 'Always allow'"
Write-Host "   (so the agent can save, change and delete its own files with no questions)."
Start-Process explorer.exe -ArgumentList (Join-Path $Root 'extension')

Step "Done. Next: agent\SETUP.md step 7 (copy the profile, if you have one), then 8 (extension) and 9 (Claude project)."
Write-Host "   REMINDER: moving from another PC? Copy its learning\profile.md, lessons.md, history.md and the library folder here now." -ForegroundColor Yellow
Write-Host "   No profile yet? Write setup in the Claude project (SETUP.md step 10)." -ForegroundColor Yellow
