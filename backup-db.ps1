# Writes a backup of the ITAP database to .\backups\itap-<date>.dump
Get-Content (Join-Path $PSScriptRoot '.env') | Where-Object { $_ -match '^POSTGRES_PASSWORD=' } | ForEach-Object { $env:PGPASSWORD = ($_ -split '=', 2)[1].Trim() }
$bin = Join-Path $PSScriptRoot 'backend\.venv\Lib\site-packages\pgserver\pginstall\bin'
$out = Join-Path $PSScriptRoot ("backups\itap-{0}.dump" -f (Get-Date -Format 'yyyyMMdd-HHmm'))
& "$bin\pg_dump.exe" -h 127.0.0.1 -p 5433 -U itap -w -Fc -f $out itap
if ($LASTEXITCODE -eq 0) { Write-Host "Backup written: $out" }
