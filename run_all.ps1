# One-shot setup + run for Windows.
# Usage (from the project folder):  powershell -ExecutionPolicy Bypass -File run_all.ps1

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"

function Step($name, [scriptblock]$action) {
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    & $action
    if ($LASTEXITCODE) { Write-Host "FAILED: $name" -ForegroundColor Red; exit 1 }
}

Step "Create virtual environment" { if (!(Test-Path .venv)) { python -m venv .venv } }
Step "Install packages" { & $py -m pip install -r requirements.txt }

New-Item -ItemType Directory -Force data\raw | Out-Null
if (!(Test-Path data\raw\en_full.txt)) {
    Write-Host "`n=== Download dataset ===" -ForegroundColor Cyan
    Invoke-WebRequest -Uri "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/en/en_full.txt" -OutFile data\raw\en_full.txt
}

Step "Clean dataset" { & $py scripts\prepare_data.py --input data\raw\en_full.txt }
Step "Run tests" { & $py -m pytest -q }
Step "Scaling benchmark" { & $py scripts\benchmark.py }

Write-Host "`nOpen http://127.0.0.1:8000  (Ctrl+C to stop)" -ForegroundColor Green
& $py -m uvicorn app.main:app
