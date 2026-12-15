<h1 align="center">FelixPorn API</h1>
<p align="center"><em>A self-hosted API that resolves felixporn.com videos into stream and download links</em></p>

<div align="center">
    <a href="https://github.com/Exon101x/unofficial-felixporn-api/actions/workflows/ci.yml"><img src="https://github.com/Exon101x/unofficial-felixporn-api/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
    <a href="https://pypi.org/project/felixdl/"><img src="https://img.shields.io/pypi/v/felixdl" alt="PyPI version"></a>
    <a href="https://pypi.org/project/felixdl/"><img src="https://img.shields.io/pypi/pyversions/felixdl" alt="Python versions"></a>
    <a href="https://github.com/Exon101x/unofficial-felixporn-api/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT licence"></a>
</div>

---

# Disclaimer

> [!IMPORTANT]
> This is an unofficial and unaffiliated project. The site serves adult material.
> Use it only where that is lawful for you, and never for private or non-consensual
> content. Read [docs/CAUTION.md](docs/CAUTION.md) before you download or share
> anything. No warranty is given.

---

# Features

| Category | Details |
|---|---|
| **Resolve** | A page URL, a slug or a numeric id becomes stream and download links |
| **Qualities** | Available qualities from the upstream site, best last |
| **Byte pipe** | `Range` and `HEAD` support for seeking and resumable downloads |
| **Batch and browse** | Batch resolve, search, and browse filters for category, tag, duration, upload date and sorting |
| **Browser UI** | Resolve and play videos, browse/filter, and keep key-specific favorites and playlists |
| **Cache** | Resolved links are cached up to their expiry; stale links get one automatic retry |
| **Auth and limits** | Static keys plus optional named/revocable keys with per-key rate limits |
| **Metrics** | Admin-only route request counts, status counts and average latency |
| **CLI** | Guided download plus `status`, `resolve`, `search`, `download`, and retrying `queue` |
| **Async helper** | `async_batch_download()` for concurrent, retrying downloads from Python |
| **Library** | `Api` object for embedding the resolver and the downloader in your own code |
| **UI template** | `felixdl/ui.py`, a reusable terminal look with no extra package |
| **Deploy** | Docker, docker compose, systemd and nginx examples |
| **Tests** | Unit tests in CI and `scripts/selftest.py` for live upstream checks |

---

# Installation

```bash
git clone https://github.com/Exon101x/unofficial-felixporn-api
cd unofficial-felixporn-api
cp .env.example .env
sed -i "s/^FELIX_API_KEYS=.*/FELIX_API_KEYS=$(openssl rand -hex 24)/" .env
chmod 600 .env
docker compose up -d --build
curl --fail --silent http://localhost:8000/healthz
```

The sample environment file leaves the key empty. The command above sets a
random key and keeps `.env` private and out of git. Open
`http://localhost:8000/ui`, sign in with that key, then paste a video URL, slug
or ID to resolve and play it.

Swagger UI: `http://<host>:8000/docs`. For settings and reverse-proxy guidance,
see [docs/DEPLOY.md](docs/DEPLOY.md).

## Use it as a package

```bash
pip install felixdl              # the resolver only
pip install felixdl[server]      # resolver + FastAPI server
```

```python
import asyncio
from felixdl import resolve

info = asyncio.run(resolve("spilt-milk"))
print(info.title)
for quality in info.qualities:
    print(quality.label, quality.cdn_url)
```

`resolve_sync()` is the blocking version. For queued downloads, use
`async_batch_download()` with `api_url`, `api_key`, and a list of URLs, slugs or
IDs. For repeated async resolves, reuse a
`Resolver` and close it when finished:

```python
import asyncio
from felixdl import Resolver

async def main():
    resolver = Resolver()
    try:
        info = await resolver.resolve("spilt-milk")
        print(info.title)
    finally:
        await resolver.aclose()

asyncio.run(main())
```

Set `FELIX_PROXY` in the environment for a sticky outbound proxy.

### Use it inside your code

`Api` keeps one connection and one resolve cache, and it saves files without the
server. No API key and no FastAPI are needed:

```python
from felixdl import Api

with Api() as api:                      # sync code
    info = api.resolve("spilt-milk")
    done = api.download(info, "clip.mp4", quality="1080")
    print(done.bytes, done.quality, done.complete)
```

```python
from felixdl import Api

api = Api()
info = api.resolve_sync("spilt-milk")   # blocking form
api.download_sync(info, "clip.mp4", limit=5_000_000)   # first 5 MB
```

In async code use `async with Api() as api:` and `await api.resolve(...)`,
`await api.download(...)`, or `async for chunk in api.stream(info)`. A dead link
gets one fresh resolve. Close the object with `aclose()` or `with`. See
[docs/EMBED.md](docs/EMBED.md) for the full reference and FastAPI, Flask and
worker examples.

---

# Quickstart

Resolve a video:

```bash
# Set this to the FELIX_API_KEYS value in .env.
export KEY=YOUR_KEY
curl --fail --silent --show-error -H "X-API-Key: $KEY" \
  "http://localhost:8000/api/resolve?url=spilt-milk"
```

Pipe the bytes, here the first 1 MB:

```bash
curl --fail --silent --show-error -H "X-API-Key: $KEY" -H "Range: bytes=0-1048575" \
  -o head.bin "http://localhost:8000/api/stream/5947-720.mp4"
```

> [!NOTE]
> `pip install felixdl` adds the `felixdl` command. Run `felixdl` with no command
> for a guided download, or `felixdl -h` for all options. It talks to a running
> API. Set `FELIX_API_URL` and `FELIX_API_KEY` first; the client key must match
> one of the server's `FELIX_API_KEYS`.

```bash
export FELIX_API_URL=http://localhost:8000 FELIX_API_KEY=YOUR_KEY
felixdl status
felixdl resolve spilt-milk
felixdl download spilt-milk -q 1080 -o spilt.mp4
felixdl download spilt-milk --limit 1048576 -o sample.mp4
```

`status` reads `/healthz` and needs no key. `download` picks the best quality when
`-q` is missing and shows a live bar with size and speed. `--limit N` stops at
at most `N` bytes and leaves a partial file; omit it (or use `0`) for no limit.
The CLI reads these values from the process environment; it does not load `.env`
itself.

---

# Endpoints

| Method | Path | Job |
|---|---|---|
| `GET` | `/api/resolve?url=` | page, slug or id to links |
| `POST` | `/api/resolve/batch` | up to `FELIX_MAX_BATCH` URLs |
| `GET` | `/api/browse?page=&q=` | latest videos or a search |
| `GET/POST/DELETE` | `/api/playlists` | private playlists for this API key |
| `GET/POST/DELETE` | `/api/favorites` | private favorites for this API key |
| `GET` | `/api/metrics` | admin-only request metrics |
| `GET/POST/DELETE` | `/api/admin/keys` | admin-only managed API key operations |
| `GET` | `/api/stream/<id>-<q>.mp4` | bytes, `Range` and `HEAD` |
| `GET` | `/api/download/<id>-<q>.mp4` | bytes as an attachment |
| `GET` | `/ui` | browser interface |
| `GET` | `/healthz` | status, cache entries, key count |

All `/api/...` routes require a key. Send it in `X-API-Key` (recommended), as a
bearer token, or in the query string if query keys are enabled. Full response
details and client examples are in [docs/API.md](docs/API.md).

---

# How it works

```
client --> your server --> felixporn page  (player payload)
              |
              +--> api.ok.ru  (MP4 links, cached)
              +--> okcdn.ru   (bytes, Range)
```

The page carries no usable link. The service decrypts the payload, asks `api.ok.ru`
for the MP4 links, caches them subject to their expiry, and can pipe the bytes.
Direct links are tied to the resolving network address; see [docs/DEPLOY.md](docs/DEPLOY.md)
for proxy configuration notes.

---

# Docs

| Page | What it covers |
|---|---|
| [docs/README.md](docs/README.md) | documentation index and reading order |
| [docs/CAUTION.md](docs/CAUTION.md) | lawful use, site rules, keys, proxies |
| [docs/API.md](docs/API.md) | endpoints, authentication, errors, client examples |
| [docs/CLI.md](docs/CLI.md) | CLI commands and flags |
| [docs/EMBED.md](docs/EMBED.md) | `Api` object, download, stream, FastAPI and Flask examples |
| [docs/DEPLOY.md](docs/DEPLOY.md) | Docker, systemd, nginx, settings, proxy |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | common errors and how to diagnose them |
| [felixdl/cli.py](felixdl/cli.py) | terminal client implementation |
| [CONTRIBUTING.md](CONTRIBUTING.md) | development setup, checks, pull requests |
| [CHANGELOG.md](CHANGELOG.md) | release history |

---

# Behaviour

* Cached links are never kept past their own expiry.
* A dead link triggers one re-resolve attempt; persistent upstream failures can
  still return `502`.
* Failures: `401` key, `404` video, `416` unsatisfiable byte range, `429` rate
  limit, `502` upstream refused.
* A cache hit avoids resolving the video again upstream.

---

# Contributing

Issues and pull requests are welcome. Setup, checks and the review steps are in
[CONTRIBUTING.md](CONTRIBUTING.md).

---

# License

This project is licensed under the **MIT License**. See the [LICENSE](LICENSE) file.

> [!CAUTION]
> The licence gives no right to the video content and comes with no warranty. For
> content rules, read [docs/CAUTION.md](docs/CAUTION.md).
