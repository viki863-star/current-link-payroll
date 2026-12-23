#!/bin/bash

# Deploy script for Current Link Payroll - Session Fix
# Date: 2026-11-06
# Purpose: Fix "Session expired" error by extending session timeout

echo "=== DEPLOYMENT STARTED ==="
echo "Timestamp: $(date)"
echo ""

# Step 1: Create backup
echo "=== Step 1: Creating backup ==="
cd /opt/current-link
backup_folder="app_backup_$(date +%F_%H%M%S)"
cp -r app "$backup_folder"
echo "Backup created: $backup_folder"
echo ""

# Step 2: Deploy latest code
echo "=== Step 2: Deploying latest code ==="
cd /opt/current-link/app
git fetch origin main
git reset --hard origin/main
echo "Code updated from GitHub"
echo ""

# Step 3: Verify the session fix was applied
echo "=== Step 3: Verifying session fix ==="
grep -A2 "SESSION_HOURS" /opt/current-link/app/.env
grep -A2 "CSRF_TIME_LIMIT" /opt/current-link/app/.env
echo ""

# Step 4: Restart service
echo "=== Step 4: Restarting service ==="
systemctl restart current-link
echo "Service restarted"
echo ""

# Step 5: Check service status
echo "=== Step 5: Service status ==="
systemctl status current-link --no-pager -l | head -15
echo ""

# Step 6: Test application
echo "=== Step 6: Testing application ==="
curl -I http://127.0.0.1:7860/login 2>/dev/null | head -5
echo ""

echo "=== DEPLOYMENT COMPLETED ==="
echo "Timestamp: $(date)"