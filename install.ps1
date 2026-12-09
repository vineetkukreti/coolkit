# ══════════════════════════════════════════════════════════════
#  coolkit one-line installer (Windows PowerShell 5.1+ / pwsh)
#
#    irm https://raw.githubusercontent.com/vineetkukreti/coolkit/main/install.ps1 | iex
#
#  Re-run any time to update. Environment overrides:
#    COOLKIT_DIR      install location        (default: $HOME\coolkit)
#    COOLKIT_BRANCH   git branch               (default: main)
#    BACKEND_PORT     app port                 (default: 8100)
#    COOLKIT_NO_OPEN  1 = don't open a browser
#    COOLKIT_NO_START 1 = install only
# ══════════════════════════════════════════════════════════════
# Everything is inside a function invoked on the last line, so a partial
# download executes nothing.

function Install-Coolkit {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"
    $RepoUrl = "https://github.com/vineetkukreti/coolkit.git"
    $PyVersion = "3.12"
    $Total = 7
    $script:Step = "starting"
    $script:Hint = ""

    function Step($n, $title, $hint) {
        $script:Step = "[$n/$Total] $title"; $script:Hint = $hint
        Write-Host ""; Write-Host $script:Step -ForegroundColor Magenta
    }
    function Ok($m)   { Write-Host "  [ok] $m" -ForegroundColor Green }
    function Info($m) { Write-Host "  $m" }
    function Warn($m) { Write-Host "  [!] $m" -ForegroundColor Yellow }
    function Have($c) { [bool](Get-Command $c -ErrorAction SilentlyContinue) }
    function Refresh-Path {
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                    [Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path
    }
    # Native commands don't throw on failure; check the exit code explicitly.
    function Run($exe) {
        & $exe @args
        if ($LASTEXITCODE -ne 0) { throw "'$exe $($args -join ' ')' failed with exit code $LASTEXITCODE" }
    }
    function Need-Winget($what) {
        if (-not (Have winget)) {
            throw "$what is missing and winget is not available. Install $what manually, then re-run."
        }
    }

    try {
        Write-Host ""; Write-Host "  coolkit installer" -ForegroundColor Magenta
        $Branch = if ($env:COOLKIT_BRANCH) { $env:COOLKIT_BRANCH } else { "main" }
        $Port = if ($env:BACKEND_PORT) { $env:BACKEND_PORT } else { "8100" }
        if ((Test-Path ".\run.sh") -and (Test-Path ".\backend\server.py")) {
            $Dir = (Get-Location).Path
        } elseif ($env:COOLKIT_DIR) { $Dir = $env:COOLKIT_DIR }
        else { $Dir = Join-Path $HOME "coolkit" }

        # ── 1 ──
        Step 1 "Checking prerequisites" "Install the missing tool shown above, then re-run."
        if (-not (Have git)) {
            Need-Winget "Git"
            Warn "git is missing; installing Git.Git with winget"
            Run winget install --id Git.Git -e --silent --accept-package-agreements --accept-source-agreements
            Refresh-Path
        }
        Ok "git found"
        if (-not (Have uv)) {
            Info "Installing uv (Python manager)..."
            Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
            $env:Path = "$HOME\.local\bin;$env:Path"
            Refresh-Path
        }
        if (-not (Have uv)) { throw "uv installed but not found on PATH; open a new terminal and re-run." }
        Ok "uv found"
        $nodeOk = $false
        if (Have node) {
            $v = (node -v).TrimStart("v")
            if ([version]$v -ge [version]"20.0") { $nodeOk = $true } else { Warn "node $v is older than 20" }
        }
        if (-not $nodeOk) {
            Need-Winget "Node.js"
            Info "Installing Node.js LTS with winget..."
            Run winget install --id OpenJS.NodeJS.LTS -e --silent --accept-package-agreements --accept-source-agreements
            Refresh-Path
            if (-not (Have node)) { throw "Node.js installed but not on PATH; open a new terminal and re-run." }
        }
        Ok "node $(node -v)"

        # ── 2 ──
        Step 2 "Getting the code ($Dir)" "Check your network. Local edits can block 'git pull --ff-only'; commit or stash them."
        if (Test-Path (Join-Path $Dir ".git")) {
            Info "Existing install found, updating..."
            Run git -C $Dir pull --ff-only
            Ok "Updated"
        } elseif ((Test-Path $Dir) -and (Get-ChildItem -Force $Dir | Select-Object -First 1)) {
            throw "$Dir exists and is not a coolkit checkout. Set COOLKIT_DIR to another folder."
        } else {
            Run git clone --depth 1 --branch $Branch $RepoUrl $Dir
            Ok "Cloned into $Dir"
        }
        Set-Location $Dir

        # ── 3 ──
        Step 3 "Setting up Python $PyVersion environment" "Try deleting $Dir\venv and re-running."
        $Py = Join-Path $Dir "venv\Scripts\python.exe"
        $reuse = $false
        if (Test-Path $Py) {
            & $Py -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
            $reuse = ($LASTEXITCODE -eq 0)
        }
        if ($reuse) { Ok "Reusing venv" } else {
            if (Test-Path "venv") { Warn "Recreating unusable venv"; Remove-Item -Recurse -Force "venv" }
            Run uv python install $PyVersion
            Run uv venv --python $PyVersion venv
            Ok "Created venv"
        }
        Run uv pip install --python $Py -r requirements.txt
        Ok "Python packages installed"

        # ── 4 ──
        Step 4 "Installing Playwright browser (Chromium)" "Run: $Dir\venv\Scripts\playwright.exe install chromium"
        Run (Join-Path $Dir "venv\Scripts\playwright.exe") install chromium
        Ok "Chromium ready"

        # ── 5 ──
        Step 5 "Building the web app" "Try: cd $Dir\frontend-src; npm ci; npm run build"
        Push-Location frontend-src
        try {
            Run npm.cmd ci --no-audit --no-fund --loglevel=error
            Run npm.cmd run build --silent
        } finally { Pop-Location }
        if (-not (Test-Path "frontend\index.html")) { throw "Build finished but frontend\index.html is missing" }
        Ok "Frontend built"

        # ── 6 ──
        Step 6 "Configuring" "Check write permissions on $Dir\config"
        New-Item -ItemType Directory -Force -Path "data\logs" | Out-Null
        $envFile = Join-Path $Dir "config\.env"
        if (-not (Test-Path $envFile)) { Copy-Item "config\env.example" $envFile; Ok "Created config\.env" }
        else { Ok "Keeping existing config\.env" }
        if (-not (Select-String -Path $envFile -Pattern '^JWT_SECRET=.+' -Quiet)) {
            $bytes = New-Object byte[] 32
            [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
            $secret = -join ($bytes | ForEach-Object { $_.ToString("x2") })
            Add-Content -Path $envFile -Value "`n# Generated by install.ps1 -- signs login sessions. Keep private.`nJWT_SECRET=$secret"
            Ok "Generated a private JWT_SECRET (not shown)"
        } else { Ok "JWT_SECRET already set" }

        $starter = Join-Path $Dir "start.ps1"
        if (-not (Test-Path $starter)) { throw "start.ps1 is missing from $Dir (update the checkout)." }
        $shell = New-Object -ComObject WScript.Shell
        $targets = @(
            (Join-Path ([Environment]::GetFolderPath("Desktop")) "coolkit.lnk"),
            (Join-Path ([Environment]::GetFolderPath("Programs")) "coolkit.lnk")
        )
        foreach ($lnk in $targets) {
            $s = $shell.CreateShortcut($lnk)
            $s.TargetPath = "powershell.exe"
            $s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$starter`""
            $s.WorkingDirectory = $Dir
            $s.Description = "Start coolkit"
            $s.Save()
        }
        Ok "Desktop and Start-menu shortcuts created"

        # ── 7 ──
        Step 7 "Detecting AI engines" ""
        $found = @()
        foreach ($t in "claude", "codex", "agy", "ollama") {
            if (Have $t) { $found += $t; Ok "$t found" } else { Info "$t not found" }
        }
        if ($found.Count -eq 0) {
            Warn "No AI engine detected. Easiest option, Claude Code:"
            Info "  npm install -g @anthropic-ai/claude-code   then run 'claude' once to log in"
            Info "  (or add a Gemini/NVIDIA API key later in the app's Settings)"
        }
    } catch {
        Write-Host ""
        Write-Host "Install failed during: $script:Step" -ForegroundColor Red
        Write-Host "  $($_.Exception.Message)" -ForegroundColor Red
        if ($script:Hint) { Write-Host "  Hint: $script:Hint" -ForegroundColor Yellow }
        Write-Host "  Fix the problem and re-run the same command; the installer is safe to re-run."
        return
    }

    $Url = "http://localhost:$Port/register"
    if ($env:COOLKIT_NO_START -ne "1") {
        Write-Host ""; Write-Host "Starting coolkit..."
        $env:BACKEND_PORT = $Port
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $starter -Path "/register" `
            $(if ($env:COOLKIT_NO_OPEN -eq "1") { "-NoOpen" })
        if ($LASTEXITCODE -ne 0) { Warn "coolkit did not start. See $Dir\data\logs\backend.log" }
    }

    $ai = if ($found.Count) { $found -join ", " } else { "none" }
    Write-Host ""
    Write-Host "==================================================" -ForegroundColor Cyan
    Write-Host "  Installed:   $Dir"
    Write-Host "  Open:        $Url"
    Write-Host "  Start again: the 'coolkit' Desktop / Start-menu shortcut"
    Write-Host "               (or: powershell -ExecutionPolicy Bypass -File `"$starter`")"
    Write-Host "  Update:      re-run the install command"
    Write-Host "  AI engines:  $ai"
    Write-Host "--------------------------------------------------" -ForegroundColor Cyan
    Write-Host "  Next: Create your account, then the setup wizard will" -ForegroundColor Green
    Write-Host "        connect your AI, read your resume and log you in to LinkedIn and Naukri." -ForegroundColor Green
    Write-Host "==================================================" -ForegroundColor Cyan
}

Install-Coolkit
