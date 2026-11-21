# LAN Hostname Access (`crosscut.local`)

CrossCut can be reached on the LAN by hostname — for example
`http://crosscut.local` — instead of using a raw IP address such as
`http://192.168.1.25:8000`.

This is a **convenience feature only**. IP-based access remains the primary
fallback and is always available.

> **Note:** the production Pi's hostname is `gaga`, so Avahi advertises
> `gaga.local`, not `crosscut.local`, unless the Pi is renamed as described
> below. For HTTPS (needed for the PWA) see `docs/https.md`.

---

## Architecture

```text
LAN browser
  ↓
http://crosscut.local
  ↓
Avahi / mDNS resolves crosscut.local to the Raspberry Pi
  ↓
NGINX listens on ports 80 and 8000
  ↓
NGINX proxies to Gunicorn on 127.0.0.1:8001
  ↓
Django / greenacres.wsgi
```

Most modern operating systems support **mDNS (Multicast DNS)**, which lets
devices advertise and discover names ending in `.local` without requiring any
router or DNS configuration. With the Raspberry Pi hostname set to `crosscut`,
Avahi advertises `crosscut.local` and NGINX becomes the LAN-facing front door
for CrossCut.

---

## Server-side setup

The commands below assume the current production Raspberry Pi paths:

```bash
APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
```

### 1. Install and enable NGINX + Avahi

```bash
sudo apt update
sudo apt install -y nginx avahi-daemon
sudo systemctl enable --now nginx
sudo systemctl enable --now avahi-daemon
```

### 2. Set the server hostname

On the Raspberry Pi (or other host running CrossCut), set the system hostname
to `crosscut`:

```bash
sudo hostnamectl set-hostname crosscut
```

Reboot, or restart the `avahi-daemon` service so the new name is advertised
immediately:

```bash
sudo systemctl restart avahi-daemon
```

Reboot after changing the hostname:

```bash
sudo reboot
```

### 3. Django configuration (already done)

`ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` in `settings.py` include
`crosscut.local`, `greenacres.local`, `raspberrypi.local`, `localhost`, and
`127.0.0.1` so Django accepts requests proxied through NGINX as well as local
health checks.

### 4. Gunicorn listens only on localhost

`$APP_DIR/run_prod.sh` binds Gunicorn to `127.0.0.1:8001`, so it is never
exposed directly to the LAN. NGINX owns both public ports: `:80` and `:8000`,
so existing IP-based access at `http://<server-ip>:8000` continues to work.

### 5. Install the NGINX site config

The repository now includes a production-ready site config at
`deploy/nginx/crosscut.conf`. `deploy.sh` now installs and refreshes this
config automatically during deployment; the commands below are mainly for the
first-time bootstrap on the Raspberry Pi:

```bash
sudo mkdir -p /etc/nginx/sites-available /etc/nginx/sites-enabled
sed "s|__APP_DIR__|$APP_DIR|g" "$APP_DIR/deploy/nginx/crosscut.conf" | \
  sudo tee /etc/nginx/sites-available/crosscut >/dev/null
sudo ln -sf /etc/nginx/sites-available/crosscut /etc/nginx/sites-enabled/crosscut
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx
```

### 6. Confirm the CrossCut systemd service

Check the current service definition:

```bash
sudo systemctl cat crosscut
```

It should run:

```ini
ExecStart=/home/bamaham93/Documents/GA-Local/run_prod.sh
```

### 7. File permission check for NGINX static/media access

Because NGINX runs as `www-data`, ensure it can traverse the project path:

```bash
chmod o+x /home/bamaham93
chmod o+x /home/bamaham93/Documents
chmod o+x "$APP_DIR"
chmod o+x "$PROJECT_DIR"
```

### 8. Deployment flow

`deploy.sh` now:

- collects static files
- installs NGINX automatically when missing, then enables/starts the service
- installs/refreshes the NGINX site symlink
- restarts the `crosscut` Gunicorn service
- runs `sudo nginx -t`
- reloads NGINX
- shows `crosscut` and `nginx` service status

---

## Client-side requirements

| Platform | mDNS support |
|---|---|
| macOS | ✅ Built-in (Bonjour) |
| iOS / iPadOS | ✅ Built-in |
| Android | ✅ Built-in (API 16+) |
| Linux | ✅ Built-in via `avahi-daemon` (most distros) |
| Windows 10/11 | ✅ Built-in mDNS component (enabled by default) |

If `crosscut.local` does not resolve on a particular client, fall back to the
server IP address (for example `http://192.168.1.25` or
`http://192.168.1.25:8000`; both are handled by NGINX).

---

## No router or DNS changes required

This setup relies entirely on mDNS. You do **not** need:

- DHCP reservations
- DNS entries in the router
- Firewall rule changes
- Admin access to network equipment

---

## Constraints and limitations

- `.local` resolution only works on the **same LAN segment** (no VPN
  routing unless the VPN forwards mDNS).
- If two devices on the same LAN share the hostname `crosscut`, mDNS will
  resolve to one of them unpredictably.
- mDNS is a best-effort protocol. On some networks or devices it may be
  blocked or unreliable; always use the IP address as a fallback.

---

## Discovery API

CrossCut also advertises itself via DNS-SD / Zeroconf so that client apps can
discover it automatically without knowing the IP address in advance. See the
`advertise_crosscut` management command:

~~~bash
python -m greenacres.manage advertise_crosscut \
  --host 192.168.1.25 \
  --port 8000
~~~

And the public health endpoint (unauthenticated):

```
GET /api/health/
```

Example response:

```json
{
  "status": "ok",
  "app": "CrossCut",
  "env": "production",
  "version": "000000",
  "service": {
    "name": "CrossCut",
    "type": "_crosscut._tcp.local.",
    "health_path": "/api/health/"
  }
}
```
