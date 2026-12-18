$ErrorActionPreference = 'Stop'
Set-Location "$PSScriptRoot/.."
$secret = 'qa/.venv/dashboard-password'
if (!(Test-Path $secret)) {
  New-Item -ItemType Directory -Force qa/.venv | Out-Null
  Set-Content $secret ([guid]::NewGuid().ToString('N')) -Encoding ascii
}
$env:QA_DB_PASSWORD = (Get-Content $secret -Raw).Trim()
docker compose -f compose.day13.yml up -d --wait
if ($LASTEXITCODE) {throw 'PostgreSQL startup failed'}
python -m qa.dashboard
