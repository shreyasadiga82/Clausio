param(
    [int]$Port = 8000,
    [switch]$Rebuild,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

$Root = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$WebDir = Join-Path $Root "web"
$NodeModules = Join-Path $WebDir "node_modules"
$WebDistIndex = Join-Path $WebDir "dist\index.html"

if (-not (Test-Path $VenvPython)) {
    Write-Host "[clausio] Creating Python virtual environment in .venv..." -ForegroundColor Cyan
    python -m venv (Join-Path $Root ".venv")
    & $VenvPython -m pip install -e (Join-Path $Root ".[dev]")
}

$NpmCmd = if (Get-Command npm.cmd -ErrorAction SilentlyContinue) { "npm.cmd" } else { "npm" }

if (-not (Test-Path $NodeModules)) {
    Write-Host "[clausio] Installing web dependencies (npm ci)..." -ForegroundColor Cyan
    Push-Location $WebDir
    try {
        if (Test-Path (Join-Path $WebDir "package-lock.json")) {
            & $NpmCmd ci
        } else {
            & $NpmCmd install
        }
    }
    finally {
        Pop-Location
    }
}

if ($Rebuild -or -not (Test-Path $WebDistIndex)) {
    Write-Host "[clausio] Building production web bundle (web/dist)..." -ForegroundColor Cyan
    Push-Location $WebDir
    try {
        & $NpmCmd run build
    }
    finally {
        Pop-Location
    }
}

$ApiProc = $null

function Stop-ClausioServer {
    if ($script:ApiProc -and -not $script:ApiProc.HasExited) {
        Write-Host "`n[clausio] Stopping Clausio server (PID $($script:ApiProc.Id))..." -ForegroundColor Yellow
        Stop-Process -Id $script:ApiProc.Id -Force -ErrorAction SilentlyContinue
    }
}

try {
    Write-Host "[clausio] Starting Clausio Demo Mode (single port) on http://127.0.0.1:$Port ..." -ForegroundColor Green
    $ApiProc = Start-Process `
        -FilePath $VenvPython `
        -ArgumentList @("-m", "uvicorn", "clausio.api.main:app", "--host", "127.0.0.1", "--port", "$Port") `
        -WorkingDirectory $Root `
        -NoNewWindow `
        -PassThru

    $HealthUrl = "http://127.0.0.1:$Port/health"
    $Ready = $false
    $Resp = $null
    for ($i = 0; $i -lt 60; $i++) {
        if ($ApiProc.HasExited) {
            throw "Server exited prematurely with code $($ApiProc.ExitCode)."
        }
        try {
            $Resp = Invoke-RestMethod -Uri $HealthUrl -Method Get -TimeoutSec 2
            if ($Resp.status -eq "ok") {
                $Ready = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 500
        }
    }

    if (-not $Ready) {
        throw "Timed out waiting for health check at $HealthUrl"
    }

    $AppUrl = "http://127.0.0.1:$Port"
    Write-Host ""
    Write-Host "==========================================================" -ForegroundColor Cyan
    Write-Host " Clausio is ready (Demo Mode: $($Resp.demo_mode) | LLM: OFF)" -ForegroundColor Cyan
    Write-Host "   Documents: $($Resp.documents) | Rules: $($Resp.rules) | Facts: $($Resp.facts)" -ForegroundColor White
    Write-Host "   App UI:    $AppUrl" -ForegroundColor White
    Write-Host "   API Docs:  $AppUrl/docs" -ForegroundColor White
    Write-Host " Press Ctrl+C to stop cleanly." -ForegroundColor Gray
    Write-Host "==========================================================" -ForegroundColor Cyan

    if (-not $NoBrowser) {
        Start-Process $AppUrl | Out-Null
    }

    while (-not $ApiProc.HasExited) {
        Start-Sleep -Milliseconds 500
    }
}
finally {
    Stop-ClausioServer
}
