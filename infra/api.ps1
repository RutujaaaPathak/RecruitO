<#
Starts the API with Redis. The settings live only in this process, backend\.env is not changed.

  .\infra\api.ps1              accepted code goes to the workers (distributed)
  .\infra\api.ps1 -Local       code runs in this API's own pool, Redis serves limits and cache
#>
param([switch]$Local, [int]$Port = 8000)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\common.ps1"
$env:RECRUITO_EXECUTION = if ($Local) { "local" } else { "distributed" }
$env:REDIS_URL = "redis://:$(Get-Setting REDIS_PASSWORD)@127.0.0.1:$(Get-Setting REDIS_PORT)/0"
$env:RECRUITO_METRICS_TOKEN = Get-Setting RECRUITO_METRICS_TOKEN
Set-Location $Backend
& $Python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
