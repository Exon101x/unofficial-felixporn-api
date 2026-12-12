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
* On boot the service checks the scheme, the port, the username and one TCP
  connection. Bad values print a warning and the server still starts.

See the README table for every warning.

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
