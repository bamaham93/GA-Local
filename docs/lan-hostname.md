# LAN Hostname Access (`crosscut.local`)

CrossCut can optionally be reached by its local hostname — for example
`http://crosscut.local:8000` — instead of using a raw IP address such as
`http://192.168.1.25:8000`.

This is a **convenience feature only**. IP-based access remains the primary
fallback and is always available.

---

## How it works

Most modern operating systems support **mDNS (Multicast DNS)**, which lets
devices advertise and discover names ending in `.local` without requiring any
router or DNS configuration.

When the CrossCut server's hostname is set to `crosscut`, mDNS automatically
makes it reachable at `http://crosscut.local` on the same LAN segment —
provided the client device's OS supports mDNS (macOS and most Linux
distributions do out of the box; Windows requires the mDNS component of
Bonjour or a compatible service).

---

## Server-side setup

### 1. Set the server hostname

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

### 2. Django configuration (already done)

`ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` in `settings.py` already include
`crosscut` and `crosscut.local`, so no further Django changes are needed.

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
server IP address (e.g. `http://192.168.1.25:8000`).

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

```bash
PYTHONPATH=greenacres python greenacres/manage.py advertise_crosscut \
  --host 192.168.1.25 \
  --port 8000
```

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
