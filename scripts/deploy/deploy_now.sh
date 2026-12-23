#!/bin/bash

# Deploy script for Current-Link Payroll
# Credentials are read from .env at the repo root - never hard-code them.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="$REPO_ROOT/.env"

read_env() {
    [ -f "$ENV_FILE" ] || return 1
    grep -E "^$1=" "$ENV_FILE" | head -n 1 | cut -d= -f2-
}

SERVER="$(read_env SERVER_HOST)"
PASSWORD="$(read_env SERVER_ROOT_PASSWORD)"
SERVER="${SERVER:-207.180.245.64}"
PROJECT_PATH="/opt/current-link/app"

if [ -z "$PASSWORD" ]; then
    echo "ERROR: SERVER_ROOT_PASSWORD not found in $ENV_FILE" >&2
    echo "Add it there - deploy credentials must not live in source code." >&2
    exit 1
fi

echo "=== Deploying to Production Server ==="
echo "Server: $SERVER"
echo ""

# Step 1: SSH and deploy
echo "1. Connecting to server..."
sshpass -p "$PASSWORD" ssh -o StrictHostKeyChecking=no root@$SERVER << 'EOF'

echo "2. Creating backup..."
cd /opt/current-link
BACKUP_NAME="app_backup_$(date +%F_%H%M)"
cp -r app "$BACKUP_NAME"
echo "Backup created: $BACKUP_NAME"

echo "3. Deploying latest code..."
cd app
git fetch origin main
git reset --hard origin/main
echo "Code updated to latest commit: $(git log --oneline -1)"

echo "4. Restarting service..."
systemctl restart current-link
sleep 3

echo "5. Checking service status..."
systemctl status current-link --no-pager -l

echo "6. Testing application..."
# serve.py listens on 7860; nothing is listening on 5000 on this server.
curl -s -o /dev/null -w "direct :7860 -> %{http_code}\n" http://127.0.0.1:7860/login
curl -s -o /dev/null -w "nginx  :80    -> %{http_code}\n" http://127.0.0.1/login

echo ""
echo "=== Deployment Complete ==="
echo "Backup: $BACKUP_NAME"
echo "Service: current-link"
echo "Check the application at: https://currentlinkgc.com"
EOF

if [ $? -eq 0 ]; then
    echo ""
    echo "✅ Deployment successful!"
    echo "You can check the application at: https://currentlinkgc.com"
else
    echo ""
    echo "❌ Deployment failed. Check SSH connection and credentials."
fi