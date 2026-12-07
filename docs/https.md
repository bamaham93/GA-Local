# HTTPS for CrossCut (private CA on the Pi)

Browsers only run service workers, and so only offer a working PWA, on HTTPS
(or `localhost`). CrossCut is on-prem, with no access to the network
equipment and no off-site access, so HTTPS comes from a private certificate
authority (CA) that lives only on the Pi. Phones trust it once by installing
its root certificate. No router, DHCP or DNS changes are needed.

The canonical address is **`https://gaga.local`**. The production Pi's hostname
is `gaga` (see `docs/deployment.md`), so Avahi advertises `gaga.local`.
`crosscut.local` is only advertised if the Pi is renamed as described in
`docs/lan-hostname.md`.

HTTP keeps working until the final cut-over step, so every step before it can
be rolled back.

## Before you start

- **Use one address and only that address.** A PWA's login session, cache and
  offline data belong to one origin, so a phone treats the IP address and the
  name as two different apps.
- **Check each phone.** Open `http://gaga.local`. Django's "Bad Request (400)"
  page means the name resolved; the 400 goes away once the host is allowed
  (this change adds `gaga.local` to `ALLOWED_HOSTS`). If a phone cannot resolve
  the name, use the server IP (`100.100.106.69`, already in the certificate) as
  the single address for everyone and ask the IT company for a DHCP
  reservation, since the Pi's address has changed before.
- **Do not hand-edit the nginx site file.** `deploy.sh` rewrites
  `/etc/nginx/sites-available/crosscut` from `deploy/nginx/crosscut.conf` on
  every deploy. TLS lives in a separate file that the repo config includes
  (step 2), so it survives deploys.

## 1. Create the CA and certificate on the Pi

Run as your normal user, not root, so the CA lands in your home directory.

Install mkcert first (`mkcert: command not found` means this was skipped):

```bash
sudo apt update && sudo apt install -y mkcert libnss3-tools
mkcert -version
```

If apt says `Unable to locate package mkcert`, download the binary instead.
`uname -m` prints `aarch64` (use `arm64`) or `armv7l` (use `arm`):

```bash
curl -JLO "https://dl.filippo.io/mkcert/latest?for=linux/arm64"
chmod +x mkcert-v*-linux-arm*
sudo mv mkcert-v*-linux-arm* /usr/local/bin/mkcert
```

Then create the CA and certificate. `mkcert` writes the two `.pem` files into
the **current directory**, so run these from one place (your home folder is
fine), and the `mv` finds them there:

```bash
mkcert -install                            # creates the private CA under $(mkcert -CAROOT)
mkcert -cert-file gaga.pem -key-file gaga-key.pem \
  gaga.local gaga localhost 127.0.0.1 100.100.106.69
ls gaga.pem gaga-key.pem                   # confirm both are here
sudo mkdir -p /etc/ssl/crosscut
sudo mv gaga.pem gaga-key.pem /etc/ssl/crosscut/
sudo chmod 600 /etc/ssl/crosscut/gaga-key.pem
ls -l /etc/ssl/crosscut/                   # both files listed
```

If `ls` says "No such file", you are in a different folder: `pwd`, then `cd` to
where the files were written. nginx reads the certificate from
`/etc/ssl/crosscut/`, which is why they are moved there.

Keep `gaga.local` and `localhost`. Keep the IP only if you might need it as a
fallback address.

**Protect the CA key.** `$(mkcert -CAROOT)/rootCA-key.pem` can mint
certificates that every phone will trust. Keep it only on the Pi, mode 600,
never in the repo, and keep one offline backup. Only `rootCA.pem` (the public
file) goes to phones.

## 2. Turn on the HTTPS listener

`deploy/nginx/crosscut.conf` includes `/etc/nginx/crosscut-tls/*.conf`. A
wildcard include that matches nothing is not an error, so deploys work before
and after this step.

```bash
cd /home/bamaham93/Documents/GA-Local
sudo mkdir -p /etc/nginx/crosscut-tls
sudo cp deploy/nginx/crosscut-tls.conf.example /etc/nginx/crosscut-tls/tls.conf
sudo nginx -t && sudo systemctl reload nginx
```

`tls.conf` does not exist until you copy it, and it needs no editing if step 1
put the certificate at the default paths. To edit it later use
`sudo nano ...`, because `/etc/nginx` is owned by root.

The existing `proxy_set_header X-Forwarded-Proto $scheme;` then reports
`https` to Django. The `listen 80` and `listen 8000` lines stay in place for
now.

## 3. Django settings

This change already allows `gaga.local` in `ALLOWED_HOSTS` and trusts
`http://` and `https://` `gaga.local` as CSRF origins. The remaining settings
are behind one environment flag, because Secure cookies are not sent over
plain HTTP and enabling them early would break login on the HTTP fallback.

Once every phone is using HTTPS, add this to `/etc/ga-local/env` and restart
the service (a normal deploy also does this):

```bash
CROSSCUT_HTTPS=1
```

That sets `SECURE_PROXY_SSL_HEADER`, `SESSION_COOKIE_SECURE` and
`CSRF_COOKIE_SECURE`. HSTS is intentionally not enabled: if the certificate
expires or a phone loses the CA, HSTS would lock that phone out of the site.

## 4. Trust the CA on each device

Only `rootCA.pem` (the public file) goes to devices, **never**
`rootCA-key.pem`. Each device must trust the CA once. Staff never use SSH; it is
only how the admin moves the file.

**Get the file off the Pi.** On the Pi, copy it somewhere easy:

```bash
cp "$(mkcert -CAROOT)/rootCA.pem" ~/rootCA.pem
```

Then from a Windows PC on the LAN (PowerShell; `scp` is part of Windows'
OpenSSH client, and it asks for the Pi account's password):

```powershell
scp bamaham93@gaga.local:rootCA.pem $HOME\Downloads\
```

**Windows PC (needed to test in Chrome or Edge there).** Without it the
address bar shows "Not secure" and service workers will not register:

```powershell
certutil -user -addstore Root "$HOME\Downloads\rootCA.pem"
```

Click Yes on the security warning, fully close and reopen the browser, then
reload `https://gaga.local`. Check with
`certutil -user -store Root | Select-String mkcert`.

**iPhone.** Use **Safari** for everything after this. iOS only lets Safari
install a PWA with a working service worker, and Chrome on iPhone cannot.

1. Give the file a `.crt` extension (`Copy-Item rootCA.pem rootCA.crt` on the
   PC) and send it to the phone, for example as an email attachment. iOS
   previews a `.pem` as text and does not offer to install it.
2. Open it. If Mail only previews it, touch and hold the attachment and choose
   Save to Files, then tap the file in the Files app.
3. Settings shows **Profile Downloaded** near the top (or look under Settings >
   General > VPN & Device Management > Downloaded Profile). Tap it and Install.
4. **Settings > General > About > Certificate Trust Settings** (scroll to the
   bottom of About) and switch on **full trust** for the mkcert root. **This
   step is separate from installing the profile and is the one most often
   missed.** Without it the phone connects, rejects the certificate and the
   page spins forever (see Troubleshooting).
5. Fully close Safari, reopen it and load `https://gaga.local`.

**Android.** Save `rootCA.pem` to the phone, then Settings > Security (or
Security & privacy) > Encryption & credentials > Install a certificate > CA
certificate, and pick the file. Android shows a "network may be monitored"
notice for any user-installed CA; that is expected. Use Chrome. Also confirm
`gaga.local` resolves there; if not, use the server IP for everyone.

## 5. Verify

1. On the Pi: `curl --cacert "$(mkcert -CAROOT)/rootCA.pem" -I https://gaga.local/`
   returns a 200 or a redirect to login.
2. On each phone (Safari on iPhone) and on the Windows PC: open `https://gaga.local`. There should be no certificate
   warning. Log in.
3. Confirm the service worker is active: DevTools > Application > Service
   Workers (use `chrome://inspect` for an Android phone; an iPhone needs Safari
   Web Inspector on a Mac).
4. Install the app from the HTTPS address (Install app or Add to Home Screen).
   Remove any shortcut that was added from an `http://` address.

## 6. Cut over and clean up

- Tell staff to use only the HTTPS address and delete old bookmarks and
  home-screen shortcuts.
- Once every phone works: set `CROSSCUT_HTTPS=1`, make the `listen 80` block
  redirect to HTTPS, and decide whether port 8000 stays (it is not needed once
  everyone is on HTTPS).
- **Renewal:** mkcert certificates last about 2 years and 3 months. Set a
  calendar reminder, rerun the `mkcert` command, replace the files in
  `/etc/ssl/crosscut/`, and run `sudo systemctl reload nginx`. Phones keep
  trusting the CA, so nothing changes on them.
- Losing the CA key means installing a new CA on every phone, which is why the
  offline backup in step 1 matters.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `mkcert: command not found` | Not installed | Step 1 install lines |
| `nano /etc/nginx/crosscut-tls/tls.conf` says the file does not exist or will not save | Not created yet, and `/etc/nginx` needs root | Copy the example (step 2); edit with `sudo nano` |
| Address bar shows "Not secure" with `https` struck through, but the page loads | This device does not trust the CA yet | Step 4 for that device, then fully restart the browser |
| iPhone shows no "Profile Downloaded" | File was a `.pem`, previewed as text | Rename to `.crt`, Save to Files, tap it in Files |
| iPhone page spins forever on `https://gaga.local`, nothing in nginx's access log | Profile installed but **full trust is off**: the phone rejects the certificate and closes the connection | Settings > General > About > Certificate Trust Settings, switch on the mkcert root |
| Login POST returns 403 right after switching between `http://` and `https://` | Stale CSRF cookie from the other scheme | Reload the login page and sign in again; clear site data if it persists |
| Chrome on iPhone loads the site but will not install the app | Only Safari can install a PWA on iOS | Use Safari |

**Telling a trust failure from a network failure.** nginx logs a request only
after the TLS handshake finishes, so a rejected certificate leaves no log line.
Watch the packets instead (phone's IP from `access.log`):

```bash
sudo apt install -y tcpdump
sudo tcpdump -ni eth0 host <phone-ip> and port 443
```

Then load the page on the phone:

- No lines at all: traffic is not reaching the Pi (wrong name, wrong network,
  cellular instead of Wi-Fi). Try `https://100.100.106.69`.
- `Flags [S]` with no `[S.]` reply: the Pi is not answering port 443.
- Handshake completes, the Pi sends about 1.6 KB (the certificate), then the
  phone sends a tiny ~30-byte packet and a `[F.]`: the phone received the
  certificate and **rejected it**. The server is fine; fix trust on the phone.

## Rollback

Do these in order:

1. If `CROSSCUT_HTTPS=1` is set, remove it from `/etc/ga-local/env` and restart
   the service (`sudo systemctl restart crosscut`). Secure cookies are not sent
   over plain HTTP, so removing HTTPS while the flag is still on would stop
   everyone from logging in on the HTTP listeners.
2. If you added a port 80 redirect to HTTPS, undo it.
3. Delete `/etc/nginx/crosscut-tls/tls.conf` and run
   `sudo systemctl reload nginx`.

Before step 6 the flag is not set, so only step 3 applies, and nothing breaks
in the meantime because the HTTP listeners stay up.

## Appendix: distributing the root certificate

Phones need `rootCA.pem` (the CA's **public** certificate). Instead of copying it
around by hand, the Pi can serve it and the admin can email it. Both use one
file, and both are optional: deploys do not depend on them.

**Only the public certificate, ever.** `rootCA-key.pem` can mint certificates
that every phone trusts. It never goes in this folder, in an email or on a
download URL. The code enforces it: the email feature refuses a file whose name
contains `key`, that contains a private key, or that holds anything other than
`CERTIFICATE` blocks, and the nginx snippet exposes one exact path.

### One-time setup on the Pi

```bash
cd /home/bamaham93/Documents/GA-Local

# 1. Copy the PUBLIC certificate next to the server certificate.
sudo cp "$(mkcert -CAROOT)/rootCA.pem" /etc/ssl/crosscut/rootCA.crt
sudo chmod 644 /etc/ssl/crosscut/rootCA.crt

# 2. Serve it at /rootCA.crt (optional include, like tls.conf).
sudo cp deploy/nginx/crosscut-ca-download.conf.example \
        /etc/nginx/crosscut-tls/ca-download.conf
sudo nginx -t && sudo systemctl reload nginx

# 3. Let the admin email it: add this line to /etc/ga-local/env, then restart.
#    CROSSCUT_CA_CERT_PATH=/etc/ssl/crosscut/rootCA.crt
sudo systemctl restart crosscut
```

### Using it

- **Download:** on the phone, open `http://gaga.local/rootCA.crt`. iPhone offers
  to install it (use Safari); Android downloads it.
- **Email:** Django admin > Operational Email Attempts > **Email root
  certificate**, enter any address and send. The page shows the certificate's
  SHA-256 fingerprint, and every send is recorded in the same audit list. It is
  superuser-only and uses the same SMTP account as the database backup email.

Either way, finish with the iPhone **Certificate Trust Settings** switch in
step 4; installing the profile alone is not enough.

### Check the fingerprint

A download over plain `http://` cannot prove who sent it: someone on the same
network could in principle swap in their own certificate. Compare the SHA-256
fingerprint before trusting it. The email and the admin page show it, the phone
shows it on the profile screen, and the Pi prints the real one:

```bash
openssl x509 -in /etc/ssl/crosscut/rootCA.crt -noout -fingerprint -sha256
```

If they match, the file is genuine. The email is the safer route when guests
share the Wi-Fi, since it does not travel over the store network.

### Turning it off

Delete `/etc/nginx/crosscut-tls/ca-download.conf` and reload nginx to stop the
download; remove `CROSSCUT_CA_CERT_PATH` from `/etc/ga-local/env` and restart
`crosscut` to disable the email button. Neither affects HTTPS itself.
