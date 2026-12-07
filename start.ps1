param(
    [int]$ApiPort = 8000,
    [int]$WebPort = 5173,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

$Root = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$WebDir = Join-Path $Root "web"
$NodeModules = Join-Path $WebDir "node_modules"

if (-not (Test-Path $VenvPython)) {
    Write-Host "[clausio] Creating Python virtual environment in .venv..." -ForegroundColor Cyan
    python -m venv (Join-Path $Root ".venv")
    & $VenvPython -m pip install -e (Join-Path $Root ".[dev]")
}

if (-not (Test-Path $NodeModules)) {
    Write-Host "[clausio] Installing web dependencies (npm install)..." -ForegroundColor Cyan
    Push-Location $WebDir
    try {
        npm install
    }
    finally {
        Pop-Location
    }
}

$ApiProc = $null
$WebProc = $null

function Stop-ClausioProcesses {
    if ($script:WebProc -and -not $script:WebProc.HasExited) {
        Write-Host "`n[clausio] Stopping frontend server (PID $($script:WebProc.Id))..." -ForegroundColor Yellow
        Stop-Process -Id $script:WebProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($script:ApiProc -and -not $script:ApiProc.HasExited) {
        Write-Host "[clausio] Stopping backend API server (PID $($script:ApiProc.Id))..." -ForegroundColor Yellow
        Stop-Process -Id $script:ApiProc.Id -Force -ErrorAction SilentlyContinue
    }
}

try {
    Write-Host "[clausio] Starting FastAPI backend on http://127.0.0.1:$ApiPort ..." -ForegroundColor Green
    $ApiProc = Start-Process `
        -FilePath $VenvPython `
        -ArgumentList @("-m", "uvicorn", "clausio.api.main:app", "--host", "127.0.0.1", "--port", "$ApiPort") `
        -WorkingDirectory $Root `
        -NoNewWindow `
        -PassThru

    $HealthUrl = "http://127.0.0.1:$ApiPort/health"
    $Ready = $false
    for ($i = 0; $i -lt 50; $i++) {
        if ($ApiProc.HasExited) {
            throw "Backend exited prematurely with code $($ApiProc.ExitCode)."
        }
        try {
            $resp = Invoke-RestMethod -Uri $HealthUrl -Method Get -TimeoutSec 2
            if ($resp.status -eq "ok") {
                $Ready = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 500
        }
    }

    if (-not $Ready) {
        throw "Timed out waiting for backend health check at $HealthUrl"
    }

    Write-Host "[clausio] Backend ready (docs: $($resp.documents), rules: $($resp.rules), facts: $($resp.facts))." -ForegroundColor Green
    Write-Host "[clausio] Starting Vite web UI on http://127.0.0.1:$WebPort ..." -ForegroundColor Green

    $NpmCmd = if (Get-Command npm.cmd -ErrorAction SilentlyContinue) { "npm.cmd" } else { "npm" }
    $WebProc = Start-Process `
        -FilePath $NpmCmd `
        -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "$WebPort") `
        -WorkingDirectory $WebDir `
        -NoNewWindow `
        -PassThru

    Start-Sleep -Seconds 2
    $UiUrl = "http://127.0.0.1:$WebPort"
    Write-Host ""
    Write-Host "==========================================================" -ForegroundColor Cyan
    Write-Host " Clausio is running (LLM: OFF by default)" -ForegroundColor Cyan
    Write-Host "   Web UI:   $UiUrl" -ForegroundColor White
    Write-Host "   API Docs: http://127.0.0.1:$ApiPort/docs" -ForegroundColor White
    Write-Host " Press Ctrl+C to stop both servers cleanly." -ForegroundColor Gray
    Write-Host "==========================================================" -ForegroundColor Cyan

    if (-not $NoBrowser) {
        Start-Process $UiUrl | Out-Null
    }

    while (-not $ApiProc.HasExited -and -not $WebProc.HasExited) {
        Start-Sleep -Milliseconds 500
    }
}
finally {
    Stop-ClausioProcesses
}
