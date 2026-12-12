# FelixPorn Downloader API

[![ci](https://github.com/Exon101x/unofficial-felixporn-api/actions/workflows/ci.yml/badge.svg)](https://github.com/Exon101x/unofficial-felixporn-api/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.12-blue)
[![license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

A self-hosted API that turns a felixporn video page into stream and download links,
and pipes the bytes through your server with full `Range` support.

> **Caution.** The site serves adult material. Use this only where it is lawful for
> you, and never for private or non-consensual content. Not affiliated with the site.
> No warranty. Read [docs/CAUTION.md](docs/CAUTION.md) first.

## Docs

| page | what it covers |
|---|---|
| [docs/README.md](docs/README.md) | the index and the reading order |
| [docs/CAUTION.md](docs/CAUTION.md) | lawful use, site rules, keys, proxies |
| [docs/API.md](docs/API.md) | endpoints, auth, errors, client examples |
| [docs/DEPLOY.md](docs/DEPLOY.md) | Docker, systemd, nginx, settings, proxy |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | each error and its fix |
| [scripts/cli.py](scripts/cli.py) | terminal client: `status`, `resolve`, `search`, `download` |
| [CONTRIBUTING.md](CONTRIBUTING.md) | setup, checks, pull requests |
| [CHANGELOG.md](CHANGELOG.md) | release history |

## How it works

```
client --> your server --> felixporn page  (player payload)
              |
              +--> api.ok.ru  (MP4 links, cached)
              +--> okcdn.ru   (bytes, Range)
```

The page carries no usable link. The service decrypts the payload, asks `api.ok.ru`
for the real MP4 links, caches them about 6 hours, and pipes the bytes. The ok.ru
links carry a `srcIp=` stamp, so use a sticky session, never `-rotate`.

## Quick start

```bash
cp .env.example .env
docker compose up -d --build
curl -s localhost:8000/healthz
```

Swagger UI: `http://<host>:8000/docs`.

## Endpoints

| method | path | job |
|---|---|---|
| `GET` | `/api/resolve?url=` | page, slug or id to links |
| `POST` | `/api/resolve/batch` | up to `FELIX_MAX_BATCH` URLs |
| `GET` | `/api/browse?page=&q=` | latest videos or a search |
| `GET` | `/api/stream/<id>-<q>.mp4` | bytes, `Range` and `HEAD` |
| `GET` | `/api/download/<id>-<q>.mp4` | bytes as an attachment |

Auth: `X-API-Key`, `?key=`, or `Bearer`.

## Behaviour

* Cached links live about 6 hours, never past their own `expires`.
* A dead link costs one re-resolve, not a `500`.
* Failures: `401` key, `404` video, `429` rate limit, `502` upstream refused.

## Licence

MIT. See [LICENSE](LICENSE).

Settings, proxy warnings and sizing: [docs/DEPLOY.md](docs/DEPLOY.md). Self-test:
`.venv/bin/python scripts/selftest.py`. CI compiles `app` and `scripts` on each push.
