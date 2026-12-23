# Deploy script for Current Link Payroll
# Credentials are read from .env at the repo root - never hard-code them.
#
# The remote script is built with a SINGLE-quoted here-string (@'...'@). The
# previous version used a double-quoted one (@"..."@), which made PowerShell
# expand $backup_folder and $(date) locally before the text ever reached the
# server. The server therefore received `backup_folder=""` and `cp -r app` with
# no destination - the command failed, nothing checked, and no backup was ever
# created. The one safety net this script exists to provide did not exist.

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

# Timestamped, never a fixed name: a fixed name meant the second deploy
# clobbered the first deploy's backup.
$backupName = "app_backup_$(Get-Date -Format 'yyyy-MM-dd_HHmm')"

# NOTE: no credential object is built here. ssh_run.py reads SERVER_HOST,
# SERVER_USER and SERVER_ROOT_PASSWORD from .env itself and opens the session,
# so the password is never turned into a SecureString, never passed as an
# argument, and never appears in this process's command line. The read above
# exists only to fail fast with a clear message when the key is missing.

# Single-quoted here-string. bash variables and command substitutions pass
# through untouched; the one value we do want from PowerShell is substituted
# explicitly afterwards.
$remoteScript = @'
set -e
cd /opt/current-link
backup_folder="__BACKUP_NAME__"
echo "=== Creating backup: $backup_folder ==="
cp -r app "$backup_folder"
echo "Backup created: $backup_folder"

echo ""
echo "=== Deploying latest code from GitHub ==="
cd /opt/current-link/app
git fetch origin main
git reset --hard origin/main
echo "Now at: $(git log --oneline -1)"

echo ""
echo "=== Installing declared dependencies ==="
.venv/bin/pip install -r requirements.txt

echo ""
echo "=== Restarting service ==="
systemctl restart current-link
sleep 4
echo "Service is: $(systemctl is-active current-link)"

echo ""
echo "=== Testing application ==="
# serve.py listens on 7860 (hardcoded) and nginx proxies to it. Port 5000 is
# not listening anywhere on this box, so curling it always failed and this
# step never verified anything.
echo -n "direct :7860 -> "
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:7860/login
echo -n "nginx  :80    -> "
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1/login
echo -n "public site   -> "
curl -s -o /dev/null -w "%{http_code}\n" https://currentlinkgc.com/login

echo ""
echo "=== Backup kept at: /opt/current-link/__BACKUP_NAME__ ==="
echo "=== Rollback if needed: git -C /opt/current-link/app reset --hard 99b649f ==="
'@

$remoteScript = $remoteScript.Replace('__BACKUP_NAME__', $backupName)

Write-Host "=== Deployment Plan ==="
Write-Host "1. SSH to server $server as $username"
Write-Host "2. Create backup: $backupName"
Write-Host "3. Deploy latest code (git fetch + reset)"
Write-Host "4. pip install -r requirements.txt into the venv"
Write-Host "5. Restart current-link"
Write-Host "6. Verify on :7860 and through nginx"
Write-Host ""
Write-Host "IMPORTANT: This overwrites your app files with origin/main."
Write-Host "A backup is created first, and nothing is deleted."
Write-Host ""

# Run it. ssh_run.py at the repo root reads the same .env, so the password
# never appears on a command line or in this file's output.
$remoteScript | python (Join-Path $PSScriptRoot "..\..\ssh_run.py")
if ($LASTEXITCODE -ne 0) {
    Write-Host "DEPLOY FAILED (exit $LASTEXITCODE)" -ForegroundColor Red
    exit $LASTEXITCODE
}
Write-Host "Deploy finished." -ForegroundColor Green
