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
    git -C $L config user.name 'Design Agent'
    git -C $L config user.email 'design-agent@localhost'
    git -C $L config credential.helper ''
    git -C $L config core.autocrlf false
    $attr = Join-Path $L '.gitattributes'
    if (-not (Test-Path $attr)) {
        # On a merge keep the lines from both sides (a lesson learned on one PC
        # must not be lost because another PC changed the same spot).
        Set-Content -Path $attr -Encoding ASCII -Value @('history.md merge=union', 'lessons.md merge=union', 'costs.jsonl merge=union')
    }
}

function Test-RemoteMain([string]$L) {
    $heads = git -C $L ls-remote --heads origin main 2>$null
    return ($LASTEXITCODE -eq 0), [bool]$heads
}

# Links learning\ to the private repository (asks for its address and key).
# Returns $true when linked.
function Connect-Learning([string]$Root) {
    $L = Join-Path $Root 'learning'
    Write-Host "   Address of the PRIVATE profile repository, e.g. https://github.com/<you>/design-agent-profile"
    Write-Host "   (agent\SETUP.md, Before you go). Press Enter to keep the profile only on this PC."
    $url = (Read-Host "   Profile repository").Trim().Trim('"')
    if (-not $url) { return $false }
    if ($url -notmatch '\.git$' -and $url -match '^https://') { $url = "$url.git" }
    Write-Host "   Paste the GitHub key for it (Contents: Read and write)."
    $token = Read-Secret "   Profile key"

    New-Item -ItemType Directory -Force -Path $L | Out-Null
    git -C $L init -q -b main
    git -C $L remote add origin (Get-KeyedUrl $url $token)
    Set-LearningRepoConfig $L
    $reached, $hasMain = Test-RemoteMain $L
    if (-not $reached) {
        Warn "could not reach the profile repository (wrong address or key?). The profile stays on this PC; run install.bat again to link it."
        Remove-Item -Recurse -Force (Join-Path $L '.git')
        Remove-Item -Force (Join-Path $L '.gitattributes') -ErrorAction SilentlyContinue
        return $false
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
        git -C $L fetch -q origin main
        git -C $L checkout -q -f -B main --track origin/main
        Set-LearningRepoConfig $L
        Ok "profile taken from the profile repository"
    } else {
        Ok "the profile repository is empty: this PC's profile goes up as its first version"
    }
    return $true
}

# Saves, merges and uploads the learning folder. -Setup offers to link it
# first (install.bat); without it an unlinked folder is just left as it is.
function Sync-Learning([string]$Root, [switch]$Setup) {
    $ErrorActionPreference = 'Continue'
    $L = Join-Path $Root 'learning'
    $hasGit = [bool](Get-Command git -ErrorAction SilentlyContinue)
    $linked = $hasGit -and (Test-Path (Join-Path $L '.git'))
    if ($Setup -and $hasGit) {
        if ($linked) {
            $reached, $null = Test-RemoteMain $L
            if (-not $reached) {
                Warn "GitHub refused the saved profile key (expired?). Paste a new one (Enter = skip):"
                $token = Read-Secret "   Profile key"
                if ($token) {
                    git -C $L remote set-url origin (Get-KeyedUrl (git -C $L remote get-url origin) $token)
                }
            }
        } else {
            $linked = Connect-Learning $Root
        }
    }
    Copy-LearningStart $Root
    if (-not $linked) {
        Write-Host "   Profile kept only on this PC (not linked to a private repository)."
        return
    }
    Set-LearningRepoConfig $L

    git -C $L add -A
    if (git -C $L status --porcelain) {
        git -C $L commit -q -m ("Learned on " + $env:COMPUTERNAME + " " + (Get-Date -Format 'yyyy-MM-dd HH:mm'))
    }
    $reached, $hasMain = Test-RemoteMain $L
    if (-not $reached) {
        Warn "could not reach the profile repository; this PC's profile is kept and goes up next time."
        return
    }
    if ($hasMain) {
        git -C $L fetch -q origin main
        $out = git -C $L merge -q --no-edit -X theirs FETCH_HEAD 2>&1
        if ($LASTEXITCODE -ne 0) {
            git -C $L merge --abort 2>$null
            Warn "the profile changed here and on GitHub in a way that can't be joined by itself. Nothing was lost; ask for help."
            Write-Host ($out | Out-String)
            return
        }
    }
    git -C $L push -q origin HEAD:main 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Warn "could not send the profile to GitHub (does the key allow writing?). It is kept here."
        return
    }
    git -C $L branch -q --set-upstream-to=origin/main main 2>$null
    Ok "profile in sync with the profile repository"
}
