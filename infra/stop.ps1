<#
Stops only the containers of this project. Running jobs get two minutes to finish. Volumes, images, PostgreSQL
and other Docker projects stay. Work that still waits remains in PostgreSQL.

  .\infra\stop.ps1             stop
  .\infra\stop.ps1 -Remove     stop and remove the containers, keep the volumes
#>
param([switch]$Remove)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\common.ps1"
$env:WORKER_DATABASE_URL = "unused"
$action = if ($Remove) { "down" } else { "stop" }
docker compose -f $Compose --env-file $Settings --profile minimal --profile distributed --profile monitoring $action
if ($LASTEXITCODE) { throw "Docker reported a problem." }
Write-Host "Stopped. Restart the API without infra\api.ps1 to run code in the API again."
