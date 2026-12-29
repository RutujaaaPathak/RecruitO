<#
Starts the optional RecruitO infrastructure. Existing containers, volumes and backend\.env are not touched.

  .\infra\start.ps1                              Redis and one worker with two slots
  .\infra\start.ps1 -Workers 2 -Slots 2          two workers
  .\infra\start.ps1 -Profile minimal             Redis only
  .\infra\start.ps1 -Monitoring                  also Prometheus and Grafana

Afterwards start the API with .\infra\api.ps1
#>
param([ValidateSet("minimal","distributed")][string]$Profile = "distributed", [ValidateRange(1,6)][int]$Workers = 1, [ValidateRange(1,8)][int]$Slots = 2, [switch]$Monitoring, [switch]$Build)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\common.ps1"
docker info --format "{{.ServerVersion}}" | Out-Null
if ($LASTEXITCODE) { throw "Docker Desktop is not running. Start it and try again." }
if ($Profile -eq "distributed") {
    docker image inspect recruito-code-runner:latest --format "{{.Id}}" | Out-Null
    if ($LASTEXITCODE) { throw "The sandbox image is missing. Run: docker build -t recruito-code-runner:latest backend/docker/code-runner" }
    $env:WORKER_DATABASE_URL = Get-WorkerDatabase
} else { $env:WORKER_DATABASE_URL = "unused" }
$env:WORKER_SLOTS = "$Slots"
$arguments = @("compose","-f",$Compose,"--env-file",$Settings,"--profile",$Profile)
if ($Monitoring) { $arguments += @("--profile","monitoring") }
$arguments += @("up","-d","--wait","--wait-timeout","180")
if ($Profile -eq "distributed") { $arguments += @("--scale","worker=$Workers") }
if ($Build) { $arguments += "--build" }
& docker @arguments
if ($LASTEXITCODE) { throw "The infrastructure did not become healthy. See: docker compose -f infra/compose.yml logs" }
Write-Host "Ready. Start the API with .\infra\api.ps1$(if ($Profile -eq 'minimal') { ' -Local' })"
if ($Monitoring) { Write-Host "Grafana: http://127.0.0.1:3001 (user admin, password in infra\.env.execution). Prometheus: http://127.0.0.1:9090" }
