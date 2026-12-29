# Keeps the learning folder (profile, lessons, history) in a PRIVATE GitHub
# repository of its own, so it is shared between PCs and never goes into the
# public code repository. Used by install.ps1 and update.ps1 (dot-sourced).
#
# learning\ is its own git checkout of that private repository. A sync:
#   1. saves what the agent learned on this PC as a commit,
#   2. takes in what was pushed from elsewhere (edits made on another PC or on
#      GitHub). For history.md, lessons.md and costs.jsonl both sides' lines
#      are kept; where both sides changed the same lines of profile.md, the
#      version already on GitHub wins (the older one stays in git history),
#   3. sends the result back to GitHub.
# Without a private repository the folder simply stays on this PC.

#
# Every git command here goes through Invoke-LearningGit, which names
# learning\.git explicitly. Plain "git -C learning ..." looks for a repository in
# the parent folders when learning\ has none, and the parent is the public CODE
# repository: a sync must never read, commit or push there.

. (Join-Path $PSScriptRoot 'daily-update.ps1')

function Invoke-LearningGit([string]$L, [string[]]$GitArgs) {
    # "credential.helper=" (no saved GitHub login, only this repository's own key)
    # is passed on each call: Windows PowerShell drops an empty argument, so
    # "git config credential.helper ''" would only print the current value.
    $prompt = $env:GIT_TERMINAL_PROMPT
    $env:GIT_TERMINAL_PROMPT = '0'
    try {
        git "--git-dir=$(Join-Path $L '.git')" "--work-tree=$L" -c credential.helper= -c core.autocrlf=false @GitArgs
    } finally { $env:GIT_TERMINAL_PROMPT = $prompt }
}

# $true only when learning\ is itself the top folder of a working repository.
function Test-LearningRepo([string]$L) {
    if (-not (Test-Path (Join-Path $L '.git'))) { return $false }
    # Empty = learning\ is the top; "learning/" = git found the code repository instead.
    $prefix = git -C $L rev-parse --show-prefix 2>$null
    return (($LASTEXITCODE -eq 0) -and (-not $prefix))
}

function Copy-LearningStart([string]$Root) {
    $L = Join-Path $Root 'learning'
    New-Item -ItemType Directory -Force -Path $L | Out-Null
    foreach ($n in 'lessons', 'history', 'profile') {
        $f = Join-Path $L "$n.md"
        if (-not (Test-Path $f)) { Copy-Item (Join-Path (Join-Path (Join-Path $Root 'agent') 'start') "$n.md") $f }
    }
}

function Read-Secret([string]$Prompt) {
    $secure = Read-Host $Prompt -AsSecureString
    return [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)).Trim()
}

function Get-KeyedUrl([string]$Url, [string]$Token) {
    # The key is kept only in this PC's learning\.git\config, never uploaded.
    if ($Token -and $Url -match '^https://') { return ($Url -replace '^https://(?:[^@/]+@)?', "https://git:$Token@") }
    return $Url
}

function Set-LearningRepoConfig([string]$L) {
    Invoke-LearningGit $L 'config', 'user.name', 'Design Agent'
    Invoke-LearningGit $L 'config', 'user.email', 'design-agent@localhost'
    Invoke-LearningGit $L 'config', 'core.autocrlf', 'false'
    $attr = Join-Path $L '.gitattributes'
    if (-not (Test-Path $attr)) {
        # On a merge keep the lines from both sides (a lesson learned on one PC
        # must not be lost because another PC changed the same spot).
        Set-Content -Path $attr -Encoding ASCII -Value @('history.md merge=union', 'lessons.md merge=union', 'costs.jsonl merge=union')
    }
}

function Test-RemoteMain([string]$L) {
    $heads = Invoke-LearningGit $L 'ls-remote', '--heads', 'origin', 'main' 2>$null
    return ($LASTEXITCODE -eq 0), [bool]$heads
}

# Links learning\ to the private repository (asks for its address and key).
# Returns nothing: afterwards ask Test-LearningRepo whether it worked.
function Connect-Learning([string]$Root) {
    $L = Join-Path $Root 'learning'
    Write-Host "   Address of the PRIVATE profile repository, e.g. https://github.com/<you>/design-agent-profile"
    Write-Host "   (agent\SETUP.md, Before you go). Press Enter to keep the profile only on this PC."
    $url = (Read-Host "   Profile repository").Trim().Trim('"')
    if (-not $url) { return }
    if ($url -notmatch '\.git$' -and $url -match '^https://') { $url = "$url.git" }
    Write-Host "   Paste the GitHub key for it (Contents: Read and write)."
    $token = Read-Secret "   Profile key"

    New-Item -ItemType Directory -Force -Path $L | Out-Null
    $dotGit = Join-Path $L '.git'
    if (Test-Path $dotGit) {
        # A damaged repository: keep it aside and link again.
        $aside = Join-Path $Root ("learning-backup-" + (Get-Date -Format 'yyyy-MM-dd-HHmmss') + "-git")
        Move-Item -Force $dotGit $aside
    }
    Invoke-LearningGit $L 'init', '-q', '-b', 'main' | Out-Null
    Invoke-LearningGit $L 'remote', 'add', 'origin', (Get-KeyedUrl $url $token)
    Set-LearningRepoConfig $L
    $reached, $hasMain = Test-RemoteMain $L
    if (-not $reached) {
        Warn "could not reach the profile repository (wrong address or key?). The profile stays on this PC; run install.bat again to link it."
        Remove-Item -Recurse -Force $dotGit
        Remove-Item -Force (Join-Path $L '.gitattributes') -ErrorAction SilentlyContinue
        return
    }
    if ($hasMain) {
        # GitHub already has a profile: it wins. Files that were here are kept aside.
        $old = Get-ChildItem -Force $L | Where-Object { $_.Name -ne '.git' }
        if ($old) {
            $backup = Join-Path $Root ("learning-backup-" + (Get-Date -Format 'yyyy-MM-dd-HHmm'))
            New-Item -ItemType Directory -Force -Path $backup | Out-Null
            $old | Move-Item -Destination $backup
            Ok "files that were in learning\ before are kept in $backup"
        }
        Invoke-LearningGit $L 'fetch', '-q', 'origin', 'main'
        Invoke-LearningGit $L 'checkout', '-q', '-f', '-B', 'main', '--track', 'origin/main' | Out-Null
        Set-LearningRepoConfig $L
        Ok "profile taken from the profile repository"
    } else {
        Ok "the profile repository is empty: this PC's profile goes up as its first version"
    }
}

# Saves, merges and uploads the learning folder. -Setup offers to link it
# first (install.bat); without it an unlinked folder is just left as it is.
function Sync-Learning([string]$Root, [switch]$Setup) {
    $ErrorActionPreference = 'Continue'
    $L = Join-Path $Root 'learning'
    Register-DailyUpdate $Root
    $hasGit = [bool](Get-Command git -ErrorAction SilentlyContinue)
    $linked = $hasGit -and (Test-LearningRepo $L)
    if ($Setup -and $hasGit) {
        if ($linked) {
            $reached, $null = Test-RemoteMain $L
            if (-not $reached) {
                Warn "GitHub refused the saved profile key (expired?). Paste a new one (Enter = skip):"
                $token = Read-Secret "   Profile key"
                if ($token) {
                    $old = Invoke-LearningGit $L 'remote', 'get-url', 'origin'
                    Invoke-LearningGit $L 'remote', 'set-url', 'origin', (Get-KeyedUrl $old $token)
                }
            }
        } else {
            Connect-Learning $Root | Out-Null
            $linked = Test-LearningRepo $L
        }
    }
    Copy-LearningStart $Root
    if (-not $linked) {
        if ((-not $Setup) -and (Test-Path (Join-Path $L '.git'))) {
            Warn "the link to the profile repository is damaged. Run install.bat to link it again."
        }
        Write-Host "   Profile kept only on this PC (not linked to a private repository)."
        return
    }
    Set-LearningRepoConfig $L

    Invoke-LearningGit $L 'add', '-A'
    if (Invoke-LearningGit $L 'status', '--porcelain') {
        Invoke-LearningGit $L 'commit', '-q', '-m', ("Learned on " + $env:COMPUTERNAME + " " + (Get-Date -Format 'yyyy-MM-dd HH:mm'))
    }
    $reached, $hasMain = Test-RemoteMain $L
    if (-not $reached) {
        Warn "could not reach the profile repository; this PC's profile is kept and goes up next time."
        return
    }
    if ($hasMain) {
        Invoke-LearningGit $L 'fetch', '-q', 'origin', 'main'
        $out = Invoke-LearningGit $L 'merge', '-q', '--no-edit', '-X', 'theirs', 'FETCH_HEAD' 2>&1
        if ($LASTEXITCODE -ne 0) {
            Invoke-LearningGit $L 'merge', '--abort' 2>$null
            Warn "the profile changed here and on GitHub in a way that can't be joined by itself. Nothing was lost; ask for help."
            Write-Host ($out | Out-String)
            return
        }
    }
    Invoke-LearningGit $L 'push', '-q', 'origin', 'HEAD:main' 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Warn "could not send the profile to GitHub (does the key allow writing?). It is kept here."
        return
    }
    Invoke-LearningGit $L 'branch', '-q', '--set-upstream-to=origin/main', 'main' 2>$null
    Ok "profile in sync with the profile repository"
}
