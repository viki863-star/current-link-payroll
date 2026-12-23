#!/bin/bash

# CURRENT LINK PAYROLL - DEPLOYMENT SCRIPT
# Date: 2026-11-06
# Purpose: Deploy session timeout fix

echo "=============================================="
echo "  CURRENT LINK PAYROLL - DEPLOYMENT SCRIPT"
echo "  Date: $(date +%Y-%m-%d_%H:%M:%S)"
echo "=============================================="
echo ""

# Step 1: Create backup
echo "[1/5] Creating backup..."
BACKUP_NAME="app_backup_$(date +%Y%m%d_%H%M%S)"
cd /opt/current-link
cp -r app "$BACKUP_NAME"
if [ $? -eq 0 ]; then
    echo "      ✓ Backup created: $BACKUP_NAME"
else
    echo "      ✗ Backup failed!"
    exit 1
fi
echo ""

# Step 2: Deploy latest code from GitHub
echo "[2/5] Deploying latest code..."
cd /opt/current-link/app
git fetch origin main
git reset --hard origin/main
if [ $? -eq 0 ]; then
    echo "      ✓ Code updated successfully"
else
    echo "      ✗ Git update failed!"
    exit 1
fi
echo ""

# Step 3: Verify session fix
echo "[3/5] Verifying session timeout fix..."
if grep -q "SESSION_HOURS" app/__init__.py; then
    echo "      ✓ Session fix detected in code"
    grep "SESSION_HOURS\|CSRF_TIME_LIMIT" .env
else
    echo "      ⚠ Session fix not found in app/__init__.py"
fi
echo ""

# Step 4: Restart service
echo "[4/5] Restarting service..."
systemctl restart current-link
if [ $? -eq 0 ]; then
    echo "      ✓ Service restarted successfully"
else
    echo "      ✗ Service restart failed!"
    exit 1
fi
echo ""

# Step 5: Verify service status
echo "[5/5] Verifying service..."
sleep 2
systemctl status current-link --no-pager | head -5
echo ""

echo "=============================================="
echo "  DEPLOYMENT COMPLETED SUCCESSFULLY!"
echo "  Check the service status above"
echo "=============================================="
echo ""
echo "Test the application:"
echo "  curl -I http://127.0.0.1:7860/login"
echo ""
echo "If session timeout error still occurs, try logging out and back in."