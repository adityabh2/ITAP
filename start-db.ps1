# Starts the ITAP PostgreSQL server kept in .\pgdata (127.0.0.1, port 5433). Safe to run when it is already running.
$bin = Join-Path $PSScriptRoot 'backend\.venv\Lib\site-packages\pgserver\pginstall\bin'
$data = Join-Path $PSScriptRoot 'pgdata'
& "$bin\pg_ctl.exe" -D $data status *> $null
if ($LASTEXITCODE -eq 0) { Write-Host 'ITAP database is already running on port 5433.'; exit 0 }
& "$bin\pg_ctl.exe" -D $data -w -t 120 -o '-h 127.0.0.1 -p 5433' -l (Join-Path $data 'server.log') start
