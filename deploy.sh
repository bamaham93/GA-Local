cat > /home/bamaham93/Documents/GA-Local/deploy.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
VENV_BIN="$APP_DIR/venv/bin"
BRANCH="main"

echo "=== Deploy start: $(date -Iseconds) ==="

cd "$APP_DIR"

# Ensure scripts stay runnable even if git flips perms / CRLF
sed -i 's/\r$//' "$APP_DIR/deploy.sh" "$APP_DIR/run_prod.sh" 2>/dev/null || true
chmod 755 "$APP_DIR/deploy.sh" "$APP_DIR/run_prod.sh" 2>/dev/null || true

echo "Fetch origin/$BRANCH"
git fetch origin "$BRANCH"

echo "Reset to origin/$BRANCH"
git reset --hard "origin/$BRANCH"

echo "Install Python deps"
"$VENV_BIN/pip" install --upgrade pip
"$VENV_BIN/pip" install -r "$APP_DIR/requirements.txt"

echo "Migrate"
cd "$PROJECT_DIR"
"$VENV_BIN/python" manage.py migrate --noinput

echo "Collect static"
"$VENV_BIN/python" manage.py collectstatic --noinput

echo "Restart crosscut (Gunicorn)"
sudo systemctl restart crosscut
sudo systemctl is-active --quiet crosscut

echo "Status"
sudo systemctl status crosscut --no-pager -l

echo "=== Deploy complete: $(date -Iseconds) ==="
EOF

chmod 755 /home/bamaham93/Documents/GA-Local/deploy.sh
