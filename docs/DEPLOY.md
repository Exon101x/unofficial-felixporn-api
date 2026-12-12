# Deploy

The service needs outbound HTTPS to the site, to `api.ok.ru` and to the CDN.
No database, no disk writes.

## Docker

```bash
cp .env.example .env
sed -i "s/change-me-please/$(openssl rand -hex 24)/" .env
docker compose up -d --build
curl -s localhost:8000/healthz
```

Set `FELIX_PUBLIC_BASE_URL` in `.env` when a reverse proxy sits in front, so the
links in the JSON point at the public name.

## systemd

```bash
sudo useradd -r -s /usr/sbin/nologin felixdl
sudo mkdir -p /opt/felixdl && sudo cp -r . /opt/felixdl
cd /opt/felixdl && sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example .env && sudo nano .env
sudo chown -R felixdl:felixdl /opt/felixdl
sudo cp felixdl.service /etc/systemd/system/
sudo systemctl enable --now felixdl
journalctl -u felixdl -f
```

The unit listens on `127.0.0.1:8000`, so put nginx in front.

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

| env | default | meaning |
|---|---|---|
| `FELIX_API_KEYS` | *(generated)* | comma separated accepted keys |
| `FELIX_PUBLIC_BASE_URL` | *(from request)* | absolute URLs in responses |
| `FELIX_RESOLVE_TTL` | `900` | cache TTL for resolved links (s) |
| `FELIX_MAX_CACHE` | `2000` | cached videos |
| `FELIX_RATE_LIMIT` | `120` | metadata calls / key / minute, `0` = off |
| `FELIX_MAX_STREAMS` | `32` | concurrent byte pipes |
| `FELIX_MAX_BATCH` | `20` | urls per batch call |
| `FELIX_ALLOW_QUERY_KEY` | `1` | allow `?key=` |
| `FELIX_PROXY` | *(none)* | outbound proxy, sticky session |
| `FELIX_CONNECT_TIMEOUT` / `FELIX_READ_TIMEOUT` | `20` / `120` | upstream timeouts (s) |

## Outbound proxy

Use a proxy when the server cannot reach the site, or when the site refuses the
server's IP. A proxy is also the way to fix `ok.ru refused the lookup: IP_BLOCKED`.

```
FELIX_PROXY=http://USER-country-sg-city-singapore-session-NAME:PASS@gw.example.com:8080
```

Rules:

* Keep the username stable. The service looks for `-session-`.
* Never use a rotating username. The ok.ru links carry the resolving IP, so a new
  IP on the next request makes the cached link useless.

### Picking a sticky session name

Most providers put the session in the proxy username.

* Replace `NAME` with a short fixed label, for example `felix1`.
* Keep the label the same on every boot. Each label gets an exit IP, and that IP
  stays for as long as the session lives.
* Use a different label for a second server on the same proxy account.

### Startup warnings

The service checks `FELIX_PROXY` on boot. A bad value prints a warning and the
server still starts. The password is never printed.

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

The last warning is a real network test. The others only read the value.

## Sizing

Streaming is I/O bound.

* 1 vCPU and 1 GB RAM handles a handful of viewers.
* Bandwidth is the limit, not CPU.
* One 480p film is about 0.5-1.5 GB. One 1080p film is 2-3 GB.
* Hand out `direct` links when the client does not need the server to relay.

## Health

`GET /healthz` returns `200` and a small JSON body when the app is up. It does not
call the site, so it stays green while the site is down. Use it for the container
health check and for uptime monitors.
