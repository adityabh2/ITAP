# Starts the ITAP API on http://127.0.0.1:8000 against the local ITAP database. Reads settings from .env; prints no secrets.
& (Join-Path $PSScriptRoot 'start-db.ps1')
Get-Content (Join-Path $PSScriptRoot '.env') | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*=' } | ForEach-Object {
    $k, $v = $_ -split '=', 2
    Set-Item -Path "env:$($k.Trim())" -Value $v.Trim()
}
$pw = [uri]::EscapeDataString($env:POSTGRES_PASSWORD)
$env:DATABASE_URL = "postgresql+psycopg://$($env:POSTGRES_USER):$pw@127.0.0.1:5433/$($env:POSTGRES_DB)"
Set-Location (Join-Path $PSScriptRoot 'backend')
& '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 8000
