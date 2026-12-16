# Deploy

The service needs outbound HTTPS to the upstream site, `api.ok.ru` and the CDN.
Resolved-link cache remains in memory. Managed API keys, favorites and playlists
are stored in SQLite at `FELIX_DATABASE_PATH`.

## Docker

```bash
cp .env.example .env
sed -i "s/^FELIX_API_KEYS=.*/FELIX_API_KEYS=$(openssl rand -hex 24)/" .env
chmod 600 .env
docker compose up -d --build
curl --fail --silent http://localhost:8000/healthz
```

The sample key is a placeholder; replace it before exposing the service. Keep
`.env` private. Set `FELIX_PUBLIC_BASE_URL` to a trusted public URL when absolute
links are needed (especially behind a reverse proxy). Without it, response links
are relative; the service does not trust incoming `Host` or `X-Forwarded-*`
headers to construct public URLs.

Useful Docker commands:

```bash
docker compose logs -f felixdl
docker compose restart felixdl
docker compose down
```

Changing an environment variable requires recreating the container:
`docker compose up -d --force-recreate`.
The compose file mounts a named `felixdl-data` volume at `/data`, so SQLite
data survives container replacement. Back up that volume along with your
configuration.

## systemd

```bash
sudo useradd -r -s /usr/sbin/nologin felixdl
sudo mkdir -p /opt/felixdl && sudo cp -r . /opt/felixdl
cd /opt/felixdl && sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example .env
sudo sed -i "s/^FELIX_API_KEYS=.*/FELIX_API_KEYS=$(openssl rand -hex 24)/" .env
sudo chmod 600 .env
sudo chown -R felixdl:felixdl /opt/felixdl
sudo cp felixdl.service /etc/systemd/system/
sudo systemctl enable --now felixdl
journalctl -u felixdl -f
```

The unit listens on `127.0.0.1:8000`, so put nginx in front.
After changing `/opt/felixdl/.env`, apply it with
`sudo systemctl restart felixdl`.

## nginx

```bash
sudo cp nginx.conf.example /etc/nginx/sites-available/felixdl
sudo ln -s /etc/nginx/sites-available/felixdl /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo apt install certbot python3-certbot-nginx -y
sudo certbot --nginx -d api.yourdomain.com
```

The sample vhost turns proxy buffering off. Without that, Range seeks stall and
large downloads crawl.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `FELIX_API_KEYS` | generated if empty | Comma-separated accepted keys; generated keys change on each boot |
| `FELIX_ADMIN_KEY` | disabled | Separate secret for managed-key administration and metrics |
| `FELIX_DATABASE_PATH` | `felixdl.sqlite3` | SQLite file for managed keys, favorites and playlists |
| `FELIX_PUBLIC_BASE_URL` | empty | Trusted public base URL used to make response links absolute; otherwise links are relative |
| `FELIX_BASE_URL` | `https://www.felixporn.com` | Upstream site base URL |
| `FELIX_USER_AGENT` | built-in browser user agent | User-Agent sent upstream |
| `FELIX_RESOLVE_TTL` | `900` | Fallback cache TTL in seconds when upstream gives no expiry; with upstream expiry, raises the six-hour cache cap when set higher |
| `FELIX_MAX_CACHE` | `2000` | Maximum number of cached entries |
| `FELIX_RATE_LIMIT` | `120` | Metadata requests per key per minute; `0` disables the limit |
| `FELIX_MAX_STREAMS` | `32` | Concurrent stream and download requests |
| `FELIX_MAX_BATCH` | `20` | Maximum URLs accepted per batch request |
| `FELIX_ALLOW_QUERY_KEY` | `1` | Accept `?key=` and `?api_key=`; prefer the header |
| `FELIX_PROXY` | none | Optional outbound HTTP(S) proxy |
| `FELIX_CONNECT_TIMEOUT` | `20` | Upstream connection timeout in seconds |
| `FELIX_READ_TIMEOUT` | `120` | Upstream read timeout in seconds |

Use an `FELIX_ADMIN_KEY` different from every API key. Managed keys are created
and revoked through `/api/admin/keys`; `FELIX_API_KEYS` entries remain
environment-managed. Keep the SQLite file private and include it in backups.

The API server uses `FELIX_API_KEYS` (plural). The CLI client uses
`FELIX_API_KEY` (singular) and `FELIX_API_URL`; set the client key to one of the
server's accepted keys.

## Outbound proxy

If your deployment is permitted to use an outbound proxy, configure it with
`FELIX_PROXY`. Check the provider's terms and the upstream site's rules.

```
FELIX_PROXY=http://USER-country-sg-city-singapore-session-NAME:PASS@gw.example.com:8080
```

Guidance:

* Keep the username stable. The service looks for `-session-`.
* The resolved links can be tied to the egress IP. If your provider supports
  sessions, keep the same session for resolving and streaming.

### Picking a sticky session name

Most providers put the session in the proxy username.

* Replace `NAME` with a short fixed label, for example `felix1`.
* Keep the label the same on every boot. Each label gets an exit IP, and that IP
  stays for as long as the session lives.
* Use a different label for a second server on the same proxy account.

### Startup warnings

The service checks `FELIX_PROXY` on boot. Invalid or unreachable proxy settings
print a warning; the server still starts. The proxy password is not printed.

| warning | meaning | what to do |
|---|---|---|
| `is not a valid URL` | cannot parse the value | use `http://user:pass@host:port` |
| `scheme is '...'` | not `http` or `https` | use an HTTP proxy |
| `has no host name` | empty host | add the proxy host |
| `has no port (expected host:port)` | missing port | add `:port` |
| `port is not a valid TCP port (1-65535)` | text or out of range | use a number from 1 to 65535 |
| `username looks like a rotating proxy` | username has `rotate` | use a sticky session name |
| `username has no sticky session marker` | no `-session-` | add `-session-<name>` |
| `host:port is not reachable as an HTTP proxy (...)` | a TCP test failed in 3 s | check host, port and network |

The last warning is a network test. The other checks inspect the configured
value.

## Sizing

Streaming is I/O-bound. Treat these numbers as rough starting points and monitor
your own traffic and bandwidth.

* CPU usage is usually lower than bandwidth usage.
* Video sizes vary by content and quality; estimate storage and egress from your
  own usage.
* Direct CDN links avoid using your server as a byte relay, but can expire and
  may be tied to the resolving network address.

## Health

`GET /healthz` returns `200` and a small JSON body when the app is up. It does not
call the site, so a healthy response does not guarantee upstream availability.
Use it for the container health check and for uptime monitors.
