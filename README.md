# FelixPorn Downloader API

A small self-hosted API that turns a felixporn video page into download links, and
streams the bytes through your server so the site's link protection never bites a client.

```
client ──► your server ──► felixporn page   (read player payload)
                  │
                  ├──────► decrypt payload ──► api.ok.ru  (real MP4 links, cached)
                  │
                  └──────► okcdn.ru / vkuser.net  (the actual MP4, Range passthrough)
             ▲
             └── 206 Partial Content, resumable, seekable
```

## Docs

| page | what it covers |
|---|---|
| [docs/API.md](docs/API.md) | every endpoint, auth and status codes |
| [docs/DEPLOY.md](docs/DEPLOY.md) | Docker, systemd, nginx, proxy, sizing |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | each error and how to fix it |
| [CONTRIBUTING.md](CONTRIBUTING.md) | setup, checks before a push, pull request rules |
| [CHANGELOG.md](CHANGELOG.md) | release history |

## Why a proxy at all

The player no longer carries usable links. Current markup calls
`generate_mp4(<blob>, <key>, <ids>, <video id>)`; the `.../get_stream/<id>-<q>.mp4?md5=..&timestamp=..`
links next to it are decoys and answer `error 1` for every client. The service therefore

1. decrypts that blob (AES-256-CBC, PBKDF2-SHA512, 999 rounds — needs the `cryptography` package),
2. asks `api.ok.ru` with the decrypted session key for the MP4 links (144p … 2160p),
3. caches them and pipes the bytes itself.

Older markup (plaintext signed `/get_stream/...` token that 302s to a CDN URL) still works: the
resolver tries it automatically when there is no `generate_mp4` payload.

The ok.ru links carry a `srcIp=` stamp, so **the link is tied to the resolving IP**. If you use
`FELIX_PROXY`, pick a **sticky** session (`...-session-<name>` in most providers), not a rotating
one, or the server's own request will be refused.

So this service does the two-step exchange server-side, caches the resulting CDN link
(~6h, capped by the CDN's own expiry), and exposes:

* `stream_url` - bytes through your server. Works for every client, any IP, resumable.
* `direct` - the raw CDN link. Zero bandwidth cost, but treat it as best-effort:
  it has an `expires` stamp and upstream may tie it to the resolving IP.

## `FELIX_PROXY` startup warnings

On boot the service checks the value of `FELIX_PROXY`. A bad value does **not** stop the
server. It prints a warning in the log, and later requests fail with `502` if the proxy is
really unusable. The password is never printed.

| warning | meaning | what to do |
|---|---|---|
| `is not a valid URL` | the value cannot be parsed | use `http://user:pass@host:port` |
| `scheme is '...'` | the scheme is not `http` or `https` (for example `socks5`) | use an HTTP proxy; `socks5` is not supported |
| `has no host name` | the host part is empty | add the proxy host |
| `has no port (expected host:port)` | the port is missing | add `:port`, for example `:8080` |
| `port is not a valid TCP port (1-65535)` | the port is text or out of range | use a number from 1 to 65535 |
| `username looks like a rotating proxy` | the username contains `rotate` | use a sticky session name (see below) |
| `username has no sticky session marker` | the username has no `-session-` | add `-session-<name>` to the username |
| `host:port is not reachable as an HTTP proxy (...)` | a TCP connection failed within 3 s | check the host, the port and your network |

The last warning is a real network test. The others only look at the text of the value.

## Picking a sticky session name

Most providers put the session in the proxy username. The service looks for `-session-`
there. With one provider the shape is:

```
http://USER-country-sg-city-singapore-session-NAME:PASS@gw.example.com:8080
```

* Replace `NAME` with a short fixed label of your own, for example `felix1`.
* Keep the label the same on every boot. Each label gets its own exit IP, and that IP stays
  for as long as the session lives.
* Never use the `-rotate` form. It changes the exit IP on every request, so a link minted
  in one request is refused in the next.
* Use a different label if you run two servers behind the same proxy account.

Your provider may use a different marker. Check its docs, then keep the marker that holds
one IP for the whole session, and make sure the username contains the text `-session-`.

## Quick start (Docker)

```bash
cp .env.example .env
# put a real key in it:
sed -i "s/change-me-please/$(openssl rand -hex 24)/" .env
grep FELIX_API_KEYS .env

docker compose up -d --build
curl -s localhost:8000/healthz
```

Docs (Swagger UI): `http://<host>:8000/docs`

## Quick start (no Docker)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export FELIX_API_KEYS=$(openssl rand -hex 24)
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Auth

Every endpoint except `/`, `/healthz`, `/docs` needs a key:

```bash
-H "X-API-Key: YOUR_KEY"        # preferred
?key=YOUR_KEY                   # query string (browser, wget, IDM/JD2)
-H "Authorization: Bearer ..."  # also accepted
```

Set several keys with `FELIX_API_KEYS=key1,key2,key3` - handy for per-client revocation.
If you leave it empty the service generates a throwaway key at boot and prints it.

## Endpoints

### `GET /api/resolve?url=<page | /video/slug/ | slug | id>`

```bash
curl -s -H "X-API-Key: $KEY" \
  "http://localhost:8000/api/resolve?url=https://www.felixporn.com/video/spilt-milk/"
```

```json
{
  "ok": true,
  "id": "5947",
  "slug": "spilt-milk",
  "title": "Spilt Milk",
  "page_url": "https://www.felixporn.com/video/spilt-milk/",
  "thumbnail": "https://www.felixporn.com/images/thumb/5947.webp",
  "categories": ["Asian", "Big Tits", "Interracial"],
  "tags": ["Athletic", "Bald Pussy", "..."],
  "qualities": [
    {
      "label": "480",
      "height": 480,
      "stream_url": "http://localhost:8000/api/stream/5947-480.mp4",
      "download_url": "http://localhost:8000/api/download/5947-480.mp4",
      "direct": "https://vd536.okcdn.ru/?expires=1797088704495&srcIp=...&sig=...",
      "direct_expires_at": 1797088704
    },
    { "label": "720", "...": "..." },
    { "label": "1080", "...": "..." }
  ]
}
```

### `POST /api/resolve/batch`

```bash
curl -s -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"urls":["spilt-milk","5947","https://www.felixporn.com/video/yoga-pussy/"]}' \
  http://localhost:8000/api/resolve/batch
```

Per-item `{url, ok, ...}` or `{url, ok:false, error}`. Capped by `FELIX_MAX_BATCH`.

### `GET /api/browse?page=1&q=optional`

Latest videos, or `/search` results when `q` is set. Returns slug, title, thumbnail, badge.

### `GET /api/stream/<id>-<quality>.mp4`

Byte pipe. Full HTTP Range support, so players seek and download managers resume.

```bash
curl -s -H "X-API-Key: $KEY" -H "Range: bytes=0-1048575" \
  -o head.bin http://localhost:8000/api/stream/5947-720.mp4
# HTTP/1.1 206 Partial Content
# content-range: bytes 0-1048575/491382770
# content-type: video/mp4
```

Omit the quality (`/api/stream/5947.mp4`) for the best one, or override with `?quality=1080`.

### `GET /api/download/<id>-<quality>.mp4`

Same stream, `Content-Disposition: attachment` with `<Title>-<id>-<quality>.mp4`.

## Python

```python
import requests

BASE, KEY = "http://localhost:8000", "YOUR_KEY"

info = requests.get(f"{BASE}/api/resolve",
                    params={"url": "spilt-milk"},
                    headers={"X-API-Key": KEY}).json()

best = info["qualities"][-1]
with requests.get(best["stream_url"], headers={"X-API-Key": KEY}, stream=True) as r:
    r.raise_for_status()
    with open("out.mp4", "wb") as fh:
        for chunk in r.iter_content(1 << 20):
            fh.write(chunk)
```

## Node

```js
const BASE = "http://localhost:8000";
const KEY = "YOUR_KEY";

const info = await fetch(`${BASE}/api/resolve?url=spilt-milk`, {
  headers: { "X-API-Key": KEY },
}).then((r) => r.json());

const pick = info.qualities.at(-1).stream_url;
const res = await fetch(pick, { headers: { "X-API-Key": KEY } });
const buf = Buffer.from(await res.arrayBuffer());
require("fs").writeFileSync("out.mp4", buf);
```

## CLI

```bash
export FELIX_API_URL=http://localhost:8000 FELIX_API_KEY=YOUR_KEY
python scripts/cli.py resolve spilt-milk
python scripts/cli.py search yoga
python scripts/cli.py download spilt-milk -q 1080 -o spilt.mp4
```

## Configuration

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
| `FELIX_PROXY` | *(none)* | outbound proxy for reaching upstream — use a sticky session |
| `FELIX_CONNECT_TIMEOUT` / `FELIX_READ_TIMEOUT` | `20` / `120` | upstream timeouts (s) |

## Deploying on a VPS

**Docker (recommended)**

```bash
git clone/unzip this project /opt/felixdl && cd /opt/felixdl
cp .env.example .env && nano .env        # set FELIX_API_KEYS + FELIX_PUBLIC_BASE_URL
docker compose up -d --build
```

**systemd (bare metal / venv)**

```bash
sudo useradd -r -s /usr/sbin/nologin felixdl
sudo mkdir -p /opt/felixdl && sudo cp -r . /opt/felixdl
cd /opt/felixdl && sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example .env && sudo nano .env
sudo chown -R felixdl:felixdl /opt/felixdl
sudo cp felixdl.service /etc/systemd/system/
sudo systemctl enable --now felixdl
```

**nginx + TLS**

```bash
sudo cp nginx.conf.example /etc/nginx/sites-available/felixdl
sudo ln -s /etc/nginx/sites-available/felixdl /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo apt install certbot python3-certbot-nginx -y
sudo certbot --nginx -d api.yourdomain.com
```

The sample vhost disables proxy buffering - without that, Range seeks stall and speed
collapses for big files.

**Sizing:** streaming is I/O bound. A 1 vCPU / 1 GB box handles a handful of concurrent
viewers; bandwidth, not CPU, is your limit. Expect roughly 0.5-1.5 GB per 480p film,
2-3 GB per 1080p. Prefer handing out `direct` links when your clients don't need the proxy.

## Behaviour worth knowing

* **Caching:** resolved CDN links live in memory for up to ~6h (never past the CDN's own
  `expires`). A dead link mid-request triggers one automatic re-resolve and retry.
* **Range:** passed straight through; `206`, `content-range`, `accept-ranges`, `HEAD`,
  `If-Range` all behave. Players can seek; downloads can resume.
* **Failures you'll see:** `401` bad key, `404` no such video / quality,
  `429` rate limited, `502` upstream refused (blocked IP, changed markup, site down).
* **Rate limits** apply to metadata only - one 2h film is a single stream request.

## Self-test

Hits the real site, runs the whole flow including a forged dead CDN link:

```bash
.venv/bin/python scripts/selftest.py            # or: --url <some other video>
```

## Layout

```
app/config.py     env settings
app/resolver.py   page -> encrypted payload -> ok.ru links (or plaintext token), listing parser
app/cache.py      TTL + LRU
app/security.py   API keys, rate limit
app/main.py       routes + byte pipe
scripts/selftest.py, scripts/cli.py
docs/API.md, docs/DEPLOY.md, docs/TROUBLESHOOTING.md
Dockerfile, docker-compose.yml, felixdl.service, nginx.conf.example
```

## Notes

This is a scraping front-end; upstream markup can change at any time. If `resolve` starts
returning `502` with "no stream found", the page stopped carrying `flashvars` and
`app/resolver.py` needs a look. Respect the law where you run it and don't hammer the
upstream - the cache exists partly to keep request volume low.
