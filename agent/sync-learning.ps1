# The learning folder (profile, lessons, history, costs) stays on this PC only and is
# never in any git repository. Used by install.ps1 and update.ps1 (dot-sourced).
#
# Until Dec 2026 learning\ was a git checkout of a separate private repository.
# Sync-Learning ends that link on a PC that still has it: it takes in, one last
# time, what that repository has, never sends anything, and then puts git's own
# files aside. The file and function keep their old names because the older
# update.ps1 on such a PC loads them by name right after getting this version.
#
# Every git command here names learning\.git explicitly. Plain "git -C learning ..."
# looks in the parent folders when learning\ has no repository, and the parent is
# the public CODE repository: nothing here may ever read, commit or push there.

function Invoke-LearningGit([string]$L, [string[]]$GitArgs) {
    # "credential.helper=" is passed on each call: Windows PowerShell drops an empty
    # argument, so "git config credential.helper ''" would only print the value.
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

# Takes in the private repository's newest version. $false = it could not be joined.
function Receive-LastLearning([string]$L) {
    Invoke-LearningGit $L 'config', 'user.name', 'Design Agent' | Out-Null
    Invoke-LearningGit $L 'config', 'user.email', 'design-agent@localhost' | Out-Null
    Invoke-LearningGit $L 'add', '-A' 2>&1 | Out-Null
    if (Invoke-LearningGit $L 'status', '--porcelain') {
        Invoke-LearningGit $L 'commit', '-q', '-m', 'Last state before leaving the profile repository' 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { return $false }
    }
    Invoke-LearningGit $L 'fetch', '-q', 'origin', 'main' 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "   The old profile repository can't be reached (deleted?): keeping what is on this PC."
        return $true
    }
    Invoke-LearningGit $L 'merge', '-q', '--no-edit', '-X', 'theirs', 'FETCH_HEAD' 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) { return $true }
    Invoke-LearningGit $L 'merge', '--abort' 2>&1 | Out-Null
    return $false
}

function Sync-Learning([string]$Root, [switch]$Setup) {
    $ErrorActionPreference = 'Continue'
    $L = Join-Path $Root 'learning'
    $dotGit = Join-Path $L '.git'
    if (Test-Path $dotGit) {
        $hasGit = [bool](Get-Command git -ErrorAction SilentlyContinue)
        if ($hasGit -and (Test-LearningRepo $L)) {
            if (-not (Receive-LastLearning $L)) {
                Warn "the profile changed here and in the old profile repository in a way that can't be joined by itself. Nothing was lost; ask for help."
                Copy-LearningStart $Root
                return
            }
            # The repository's key is in its address: don't leave it lying in the backup.
            Invoke-LearningGit $L 'remote', 'remove', 'origin' 2>&1 | Out-Null
        }
        $aside = Join-Path $Root ("learning-backup-" + (Get-Date -Format 'yyyy-MM-dd-HHmmss') + "-git")
        Move-Item -Force $dotGit $aside
        Remove-Item -Force (Join-Path $L '.gitattributes') -ErrorAction SilentlyContinue
        Ok "the profile is no longer linked to a repository (its old versions are kept in $aside)"
    }
    Copy-LearningStart $Root
    Ok "what the agent learned stays only on this PC"
}
