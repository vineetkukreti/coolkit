# coolkit launcher for Windows (created/updated by install.ps1).
# Usage:  powershell -ExecutionPolicy Bypass -File start.ps1 [-Path /register] [-NoOpen]
# Honors env vars BACKEND_PORT (default 8100) and COOLKIT_NO_OPEN=1.
param(
    [string]$Path = "/",
    [switch]$NoOpen
)
$ErrorActionPreference = "Stop"

$Dir = $PSScriptRoot
Set-Location $Dir
$Port = if ($env:BACKEND_PORT) { [int]$env:BACKEND_PORT } else { 8100 }
$Health = "http://localhost:$Port/api/health"
$Url = "http://localhost:$Port$Path"

function Test-Health {
    try { Invoke-WebRequest -Uri $Health -UseBasicParsing -TimeoutSec 2 | Out-Null; return $true }
    catch { return $false }
}

if (Test-Health) {
    Write-Host "coolkit is already running at http://localhost:$Port"
} else {
    $uvicorn = Join-Path $Dir "venv\Scripts\uvicorn.exe"
    if (-not (Test-Path $uvicorn)) {
        Write-Host "coolkit is not installed correctly ($uvicorn missing). Re-run the installer." -ForegroundColor Red
        exit 1
    }

    # The backend reads .env from the project root; on Windows (no symlink) load
    # config\.env into the process environment instead. Values are never printed.
    $envFile = Join-Path $Dir "config\.env"
    if (Test-Path $envFile) {
        foreach ($line in Get-Content $envFile) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
                $val = $Matches[2].Trim().Trim('"').Trim("'")
                [Environment]::SetEnvironmentVariable($Matches[1], $val, "Process")
            }
        }
    }
    $env:PYTHONPATH = "$Dir;$Dir\backend"
    $env:BACKEND_PORT = "$Port"
    $env:PYTHONIOENCODING = "utf-8"

    $logDir = Join-Path $Dir "data\logs"
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    Write-Host "Starting coolkit on port $Port ..."
    Start-Process -FilePath $uvicorn `
        -ArgumentList @("backend.server:app", "--host", "127.0.0.1", "--port", "$Port") `
        -WorkingDirectory $Dir -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logDir "backend.out.log") `
        -RedirectStandardError (Join-Path $logDir "backend.log") | Out-Null

    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        if (Test-Health) { $ready = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) {
        Write-Host "coolkit did not start within 60s. See $logDir\backend.log" -ForegroundColor Red
        exit 1
    }
}

Write-Host "coolkit is running: $Url" -ForegroundColor Green
if (-not $NoOpen -and $env:COOLKIT_NO_OPEN -ne "1") { Start-Process $Url }
