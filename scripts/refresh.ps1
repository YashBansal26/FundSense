# Daily data refresh for the local FundSense database (run by Windows Task Scheduler; see README).
# Starts Docker Desktop and the database container if needed, then runs the incremental refresh.
# Safe to run any number of times: it only fetches what is missing.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir "refresh.log"
function Write-Log($msg) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $msg" | Out-File -FilePath $log -Append -Encoding utf8 }

Write-Log "refresh start"
$docker = Get-Command docker -ErrorAction SilentlyContinue
if ($docker) {
    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        $desktop = Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\Docker Desktop.exe"
        if (-not (Test-Path $desktop)) { $desktop = "C:\Program Files\Docker\Docker\Docker Desktop.exe" }
        if (Test-Path $desktop) { Write-Log "starting Docker Desktop"; Start-Process $desktop }
        for ($i = 0; $i -lt 40; $i++) { Start-Sleep 5; docker info *> $null; if ($LASTEXITCODE -eq 0) { break } }
    }
    $name = docker ps -a --filter "name=fundsense-db" --format "{{.Names}}" | Select-Object -First 1
    if ($name) {
        docker start $name *> $null
        for ($i = 0; $i -lt 30; $i++) { docker exec $name pg_isready *> $null; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep 2 }
        Write-Log "database container $name is up"
    } else { Write-Log "no fundsense-db container found; using DATABASE_URL from .env as is" }
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
Push-Location $root
& $python -m fundsense.ingest.daily *>> $log
$code = $LASTEXITCODE
Pop-Location
Write-Log "refresh finished with exit code $code"
exit $code
