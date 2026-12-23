# SSH deployment script
# Credentials are read from .env at the repo root - never hard-code them.
function Get-EnvValue([string]$Name, [string]$Default = "") {
    $envPath = Join-Path $PSScriptRoot "..\..\.env"
    if (Test-Path $envPath) {
        $line = Get-Content $envPath | Where-Object { $_ -match "^\s*$Name\s*=" } | Select-Object -First 1
        if ($line) { return ($line -replace "^\s*$Name\s*=\s*", "").Trim() }
    }
    return $Default
}

$server = Get-EnvValue 'SERVER_HOST' '207.180.245.64'
$password = Get-EnvValue 'SERVER_ROOT_PASSWORD'
if (-not $password) {
    throw "SERVER_ROOT_PASSWORD not found in .env - add it there, do not put it in this script."
}
$projectPath = "/opt/current-link/app"

# Create backup
$backupName = "app_backup_$(Get-Date -Format 'yyyy-MM-dd_HHmm')"
Write-Host "Creating backup: $backupName"

# We'll use plink if available, otherwise try ssh with expect
$commands = @"
cd /opt/current-link
cp -r app $backupName
cd app
git fetch origin main
git reset --hard origin/main
systemctl restart current-link
systemctl status current-link --no-pager -l
curl -I http://127.0.0.1:7860/login
"@

# Save commands to a file
$commands | Out-File -FilePath deploy_commands.txt -Encoding ASCII

Write-Host "Commands saved to deploy_commands.txt"
Write-Host "To execute manually, run:"
Write-Host "ssh root@$server"
Write-Host "Then run the commands from deploy_commands.txt"