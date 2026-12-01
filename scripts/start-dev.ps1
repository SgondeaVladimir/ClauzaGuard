# ClauzaGuard One-Command Local Launcher (Windows PowerShell)
# Usage: .\scripts\start-dev.ps1

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

Write-Host "=== ClauzaGuard Local Startup ===" -ForegroundColor Cyan

# 1. Verify Docker Desktop is running
$dockerCheck = docker info --format "{{.ServerVersion}}" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Docker Desktop is not running. Please open Docker Desktop, wait until it says 'Engine running', and re-run this script." -ForegroundColor Red
    exit 1
}

# 2. Start PostgreSQL + pgvector container & apply any pending Prisma migrations
Write-Host "[1/3] Starting PostgreSQL 16 + pgvector..." -ForegroundColor Yellow
docker compose up -d postgres | Out-Null
for ($i = 0; $i -lt 20; $i++) {
    $status = docker inspect -f "{{.State.Health.Status}}" clauzaguard-postgres 2>$null
    if ($status -eq "healthy") { break }
    Start-Sleep -Seconds 1
}
Write-Host "      Applying any pending database migrations..." -ForegroundColor DarkGray
pnpm db:migrate:deploy | Out-Null

# 3. Launch Python FastAPI ML Engine in a dedicated window
Write-Host "[2/3] Launching Python FastAPI ML Engine on http://127.0.0.1:8000 ..." -ForegroundColor Yellow
$uvicornExe = Join-Path $RepoRoot "services\ml-engine\.venv\Scripts\uvicorn.exe"
$mlDir = Join-Path $RepoRoot "services\ml-engine"
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$mlDir'; & '$uvicornExe' app.main:app --host 127.0.0.1 --port 8000"
)

# 4. Launch Next.js Web App in the current terminal
Write-Host "[3/3] Starting Next.js Web App on http://localhost:3000 ..." -ForegroundColor Green
pnpm --filter @clauzaguard/web dev
