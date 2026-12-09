# Stops the ITAP PostgreSQL server cleanly. Run this before copying or backing up the pgdata folder.
$bin = Join-Path $PSScriptRoot 'backend\.venv\Lib\site-packages\pgserver\pginstall\bin'
& "$bin\pg_ctl.exe" -D (Join-Path $PSScriptRoot 'pgdata') -m fast stop
