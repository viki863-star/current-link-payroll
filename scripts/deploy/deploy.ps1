# Deploy script for Current Link Payroll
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
$username = Get-EnvValue 'SERVER_USER' 'root'
$password = Get-EnvValue 'SERVER_ROOT_PASSWORD'
if (-not $password) {
    throw "SERVER_ROOT_PASSWORD not found in .env - add it there, do not put it in this script."
}
$projectPath = "/opt/current-link/app"

# Convert password to secure string
$securePassword = ConvertTo-SecureString $password -AsPlainText -Force
$credential = New-Object System.Management.Automation.PSCredential($username, $securePassword)

# Create a temporary script file
$scriptContent = @"
cd /opt/current-link
backup_folder="app_backup_20261106_session_fix"
echo "=== Creating backup: $backup_folder ==="
cp -r app $backup_folder
echo "Backup created successfully"

echo ""
echo "=== Deploying latest code from GitHub ==="
cd /opt/current-link/app
git fetch origin main
git reset --hard origin/main

echo ""
echo "=== Restarting service ==="
systemctl restart current-link

echo ""
echo "=== Verifying service status ==="
systemctl status current-link --no-pager -l | head -20

echo ""
echo "=== Testing application ==="
curl -I http://127.0.0.1:5000/login
"@

$scriptContent | Out-File -FilePath "C:\Users\user\current-link-payroll\deploy_script_remote.ps1" -Encoding utf8

Write-Host "=== Deployment Plan ==="
Write-Host "1. SSH to server $server"
Write-Host "2. Create backup: app_backup_20261106_session_fix"
Write-Host "3. Deploy latest code (git fetch + reset)"
Write-Host "4. Restart current-link service"
Write-Host "5. Verify service status"
Write-Host "6. Test application endpoint"
Write-Host ""
Write-Host "IMPORTANT: This will overwrite your current app files"
Write-Host "Backup will be created before deployment"
Write-Host ""
Write-Host "To execute: ssh root@207.180.245.64 'cd /opt/current-link && bash deploy_script_remote.sh'"