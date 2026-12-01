param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]] $PytestArgs
)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$database = "agenthr_test"
$databaseUrl = "postgresql+asyncpg://agenthr:agenthr@localhost:5433/agenthr_test"

& docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop is not running."
}

$exists = (& docker exec agenthr-postgres psql -U agenthr -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$database'" | Out-String).Trim()
if ($exists -ne "1") {
    & docker exec agenthr-postgres psql -U agenthr -d postgres -c "CREATE DATABASE $database;" | Out-Null
}

Push-Location (Join-Path $root "backend")
$previousUnpooled = $env:DATABASE_URL_UNPOOLED
try {
    $env:DATABASE_URL = $databaseUrl
    # Alembic предпочитает unpooled URL: для тестов он тоже должен указывать на agenthr_test.
    $env:DATABASE_URL_UNPOOLED = $databaseUrl
    $migrationOutput = & uv run alembic upgrade head 2>&1
    if ($LASTEXITCODE -ne 0) {
        $migrationOutput | Write-Host
        throw "Test database migrations failed."
    }
    & uv run pytest @PytestArgs 2>&1 | ForEach-Object { Write-Host $_ }
    exit $LASTEXITCODE
}
finally {
    $env:DATABASE_URL_UNPOOLED = $previousUnpooled
    Pop-Location
}
