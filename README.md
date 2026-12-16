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

# Use Felixdl

## Use it inside another project (no separate server)

Install Felixdl as a regular dependency of your Python application:

```bash
python -m pip install felixdl
```

Or add it to your project's `pyproject.toml`:

```toml
[project]
dependencies = [
    "felixdl>=1.2,<2",
]
```

The base package includes resolving and downloading. It does not require
FastAPI, an API key, or a separately deployed Felixdl service. Your application
calls the upstream site directly from its own runtime, so that environment
needs outbound network access. Reuse an `Api` instance to keep one client and
an in-memory resolve cache in async applications:

```python
import asyncio
from felixdl import Api, NotFound, UpstreamError

async def main():
    try:
        async with Api() as api:
            info = await api.resolve("spilt-milk")  # also accepts URL or numeric ID
            print(info.title, info.available())
            result = await api.download(info, "clip.mp4", quality="1080")
            print(f"Saved {result.bytes} bytes to {result.path}")
    except NotFound as exc:
        print(f"Video or quality not found: {exc}")
    except UpstreamError as exc:
        print(f"Could not resolve or download: {exc}")

asyncio.run(main())
```

For a blocking application or script, use the explicit sync methods:

```python
from felixdl import Api

api = Api()
try:
    info = api.resolve_sync("spilt-milk")
    result = api.download_sync(info, "clip.mp4", quality="1080")
    print(info.title, result.bytes)
finally:
    api.close()
```

The `*_sync()` methods run each operation on its own short-lived client. Use
the async methods above when you want to reuse one client and its cache across
multiple operations.

`Api.browse()` lists or searches upstream videos; `Api.download()` writes a
complete file by default and supports progress,
byte limits, and resuming. `Api.stream()` yields chunks for your own storage,
web response, or processing pipeline. For one-off calls, use `resolve()` /
`resolve_sync()`; for lower-level control, use `Resolver`. A stale CDN link is
automatically resolved once more. Always close a reused client with `with`,
`async with`, `close()`, or `aclose()`.

The optional `async_batch_download()` helper is different: it downloads through
a running Felixdl HTTP API and therefore takes that server's URL and API key.
You do not need it to embed direct resolving and downloading in your project.
For FastAPI/Flask integration, worker patterns, errors, and settings, see
[docs/EMBED.md](docs/EMBED.md). If your runtime needs an outbound proxy, set
`FELIX_PROXY` there; use a stable egress IP while resolved links are in use.

## Run a separate HTTP API (optional)

If you want a shared API for other machines or non-Python applications, install
the server extra with `python -m pip install "felixdl[server]"` or deploy this
repository with Docker. For a Docker deployment:

```bash
git clone https://github.com/Exon101x/unofficial-felixporn-api
cd unofficial-felixporn-api
cp .env.example .env
# Set a private FELIX_API_KEYS value in .env before exposing the service.
docker compose up -d --build
```

This server deployment is optional and is not needed for the embedded library
workflow above. Open `http://localhost:8000/ui` to use the browser interface,
or call the HTTP API from your application. For settings and reverse-proxy
guidance, see [docs/DEPLOY.md](docs/DEPLOY.md); for endpoints, see
[docs/API.md](docs/API.md).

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
