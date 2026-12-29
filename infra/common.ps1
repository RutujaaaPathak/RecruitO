# Shared by the start, stop and api scripts. Passwords are created once and stay in infra\.env.execution, which Git ignores.
$Compose = Join-Path $PSScriptRoot "compose.yml"
$Settings = Join-Path $PSScriptRoot ".env.execution"
$Backend = Join-Path (Split-Path $PSScriptRoot) "backend"
$Python = Join-Path $Backend "venv\Scripts\python.exe"

function New-Password {
    $bytes = New-Object byte[] 24
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes); $random.Dispose()
    -join ($bytes | ForEach-Object { $_.ToString("x2") })
}

if (-not (Test-Path $Settings)) {
    $lines = "COMPOSE_PROJECT_NAME=recruito-infra", "REDIS_PORT=6380", "REDIS_PASSWORD=$(New-Password)", "GRAFANA_PASSWORD=$(New-Password)", "RECRUITO_METRICS_TOKEN=$(New-Password)"
    [IO.File]::WriteAllLines($Settings, $lines)
}

function Get-Setting([string]$Name) {
    foreach ($line in [IO.File]::ReadAllLines($Settings)) { if ($line.StartsWith("$Name=")) { return $line.Substring($Name.Length + 1) } }
}

# The address of the existing database, as seen from a container. Read in memory, never written or shown.
function Get-WorkerDatabase {
    $code = "import sys;sys.path.insert(0,sys.argv[1]);from app.config import load_env;load_env();import os;from sqlalchemy.engine import make_url;u=make_url(os.environ['DATABASE_URL']);u=u.set(host='host.docker.internal') if u.host in ('localhost','127.0.0.1','::1') else u;print(u.render_as_string(hide_password=False))"
    $value = & $Python -B -c $code $Backend
    if ($LASTEXITCODE -or -not $value) { throw "DATABASE_URL was not found in backend\.env" }
    return $value
}
