# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## 1.0.0

First public release.

### Added

* `GET /api/resolve` for page URLs, slugs and numeric ids.
* `POST /api/resolve/batch` for up to `FELIX_MAX_BATCH` URLs.
* `GET /api/browse` for the latest videos and for search.
* `GET /api/stream/<id>-<quality>.mp4` and `/api/download/...` as a Range-aware
  byte pipe, with `HEAD` support.
* API key auth by header, query string or bearer token, and a per-key rate limit.
* TTL + LRU cache of resolved links, capped by the CDN expiry.
* Encrypted player payload (`generate_mp4`): AES-256-CBC decrypt, then the ok.ru
  lookup that returns the real MP4 links, from 144p up to 2160p.
* Plaintext signed token path kept as a fallback for older markup.
* One automatic re-resolve when a cached CDN link is dead.
* `FELIX_PROXY` support with startup warnings for scheme, host, port, rotating
  username and an unreachable proxy. A bad value warns, it does not stop the server.
* Clear `502` answers for proxy and network errors.
* `scripts/selftest.py`: 46 checks over crypto, resolve, the encrypted path, a
  Range round trip, stale-link recovery, batch and browse.
* `scripts/cli.py`: `resolve`, `search`, `download`.
* Docker, docker compose, systemd unit and nginx example.
* GitHub Actions workflow: install requirements, compile `app` and `scripts`.
