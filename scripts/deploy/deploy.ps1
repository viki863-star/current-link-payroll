# Deploy script for Current Link Payroll
# Server: 207.180.245.64
# Password: CurrentLink2026Safe95

$server = "207.180.245.64"
$username = "root"
$password = "CurrentLink2026Safe95"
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