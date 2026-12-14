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
> content. Read [docs/CAUTION.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/CAUTION.md) before you download or share
> anything. No warranty is given.

---

# Features

| Category | Details |
|---|---|
| **Resolve** | A page URL, a slug or a numeric id becomes stream and download links |
| **Qualities** | 480p to 2160p, best last, straight from the ok.ru mirror |
| **Byte pipe** | `Range` and `HEAD` work, so players seek and downloads resume |
| **Batch and browse** | Up to `FELIX_MAX_BATCH` URLs at once, plus latest videos and search |
| **Cache** | Links live about 6 hours, never past the CDN expiry; a dead link costs one re-resolve |
| **Auth and limits** | Per-key API key auth and a per-minute rate limit |
| **CLI** | Guided download (paste link, pick quality) plus `status`, `resolve`, `search`, `download` |
| **UI template** | `felixdl/ui.py`, a reusable terminal look with no extra package |
| **Deploy** | Docker, docker compose, systemd and nginx examples |
| **Tests** | `scripts/selftest.py`: 46 checks over crypto, resolve, Range and cache recovery |

---

# Installation

```bash
git clone https://github.com/Exon101x/unofficial-felixporn-api
cd unofficial-felixporn-api
cp .env.example .env
docker compose up -d --build
curl -s localhost:8000/healthz
```

Swagger UI: `http://<host>:8000/docs`. Settings and reverse proxy notes:
[docs/DEPLOY.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/DEPLOY.md).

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

`resolve_sync()` is the blocking version. For many calls, keep one client:

```python
from felixdl import Resolver

resolver = Resolver()
try:
    info = await resolver.resolve("spilt-milk")
finally:
    await resolver.aclose()
```

Set `FELIX_PROXY` in the environment for a sticky outbound proxy.

---

# Quickstart

Resolve a video:

```bash
curl -s -H "X-API-Key: $KEY" \
  "http://localhost:8000/api/resolve?url=spilt-milk"
```

Pipe the bytes, here the first 1 MB:

```bash
curl -s -H "X-API-Key: $KEY" -H "Range: bytes=0-1048575" \
  -o head.bin "http://localhost:8000/api/stream/5947-720.mp4"
```

> [!NOTE]
> `pip install felixdl` adds the `felixdl` command. Run `felixdl` with no command
> for a guided download, or `felixdl -h` for all options. It talks to a running
> API, so set `FELIX_API_URL` and `FELIX_API_KEY` first.

```bash
export FELIX_API_URL=http://localhost:8000 FELIX_API_KEY=YOUR_KEY
felixdl status
felixdl resolve spilt-milk
felixdl download spilt-milk -q 1080 -o spilt.mp4
```

`status` reads `/healthz` and needs no key. `download` picks the best quality when
`-q` is missing and shows a live bar with size and speed.

---

# Endpoints

| Method | Path | Job |
|---|---|---|
| `GET` | `/api/resolve?url=` | page, slug or id to links |
| `POST` | `/api/resolve/batch` | up to `FELIX_MAX_BATCH` URLs |
| `GET` | `/api/browse?page=&q=` | latest videos or a search |
| `GET` | `/api/stream/<id>-<q>.mp4` | bytes, `Range` and `HEAD` |
| `GET` | `/api/download/<id>-<q>.mp4` | bytes as an attachment |
| `GET` | `/healthz` | status, cache entries, key count |

Auth: `X-API-Key`, `?key=`, or `Authorization: Bearer`. Full reference and client
examples: [docs/API.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/API.md).

---

# How it works

```
client --> your server --> felixporn page  (player payload)
              |
              +--> api.ok.ru  (MP4 links, cached)
              +--> okcdn.ru   (bytes, Range)
```

The page carries no usable link. The service decrypts the payload, asks `api.ok.ru`
for the real MP4 links, caches them about 6 hours, and pipes the bytes. The ok.ru
links carry a `srcIp=` stamp, so use a sticky session, never `-rotate`.

---

# Docs

| Page | What it covers |
|---|---|
| [docs/README.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/README.md) | the index and the reading order |
| [docs/CAUTION.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/CAUTION.md) | lawful use, site rules, keys, proxies |
| [docs/API.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/API.md) | endpoints, auth, errors, client examples |
| [docs/CLI.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/CLI.md) | CLI commands, flags and sample screens |
| [docs/DEPLOY.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/DEPLOY.md) | Docker, systemd, nginx, settings, proxy |
| [docs/TROUBLESHOOTING.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/TROUBLESHOOTING.md) | each error and its fix |
| [felixdl/cli.py](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/felixdl/cli.py) | terminal client: `status`, `resolve`, `search`, `download` |
| [CONTRIBUTING.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/CONTRIBUTING.md) | setup, checks, pull requests |
| [CHANGELOG.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/CHANGELOG.md) | release history |

---

# Behaviour

* Cached links live about 6 hours, never past their own `expires`.
* A dead link costs one re-resolve, not a `500`.
* Failures: `401` key, `404` video, `429` rate limit, `502` upstream refused.
* A second call for the same video is fast and does not touch the site.

---

# Contributing

Issues and pull requests are welcome. Setup, checks and the review steps are in
[CONTRIBUTING.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/CONTRIBUTING.md).

---

# License

This project is licensed under the **MIT License**. See the [LICENSE](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/LICENSE) file.

MIT fits this project. It is a small, self-hosted tool, and each person runs it for
themselves. The licence is short, GitHub detects it, and it asks little of a hobby
user. AGPLv3 suits a library that others host as a service, or a project with a paid
licence model. This API is neither.

> [!NOTE]
> MIT lets you use, change and host the code, also inside closed or commercial
> products. Keep the copyright notice and the licence text with any copy.

> [!CAUTION]
> MIT is not copyleft. If you host a changed version, you do not have to publish
> your changes. It gives no right to the video content, and it comes with no
> warranty. For content rules, read [docs/CAUTION.md](https://github.com/Exon101x/unofficial-felixporn-api/blob/main/docs/CAUTION.md).
