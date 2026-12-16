# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## 1.2.0

### Added

* `Api`, a small object for using the resolver inside another project. It keeps
  one HTTP client and one resolve cache, and it adds `stream()` and `download()`
  to a file, with a byte limit, a progress callback and optional resume.
* `resolve_sync()` and `download_sync()` for code that does not use async.
* `docs/EMBED.md` with a script, a FastAPI route, a Flask route and a worker.

### Changed

* `cache_ttl()` is now a shared helper in `cache.py`, used by the new library
  layer. The server keeps its own copy and behaves as before.
* Settings, environment variable names, `main.py` and the `server` extra are
  unchanged. The base install still does not need FastAPI.

### Documentation

* New README section "Use it inside your code" and a link from the docs index.

## 1.0.2

### Added

* Browse filters and sorting for listing metadata, with page-local pagination details.
* SQLite-backed, API-key-scoped favorites and playlists in the API and browser UI.
* Admin-only request metrics and optional managed API keys with per-key rate limits.
* Retrying CLI download queues and the public `async_batch_download()` helper.

### Fixed

* Add a browser UI with API-key sign-in through a protected, browser-session
  cookie, plus resolve, quality selection, playback and download.
* Forward unsatisfiable byte-range responses (`416`) instead of treating them
  as failed CDN links, and follow redirects when opening CDN streams.
* Ensure CLI download limits cap the file at the requested byte count, and
  reject negative limits.
* Include a zero `count` when a browse page does not exist.

### Documentation

* Document byte-range failures and the CLI download limit in the README and
  focused API, CLI and troubleshooting guides; add browser UI setup and
  authentication guidance.
* Clarify secure key setup, local development and CLI environment variables;
  align endpoint and troubleshooting references with current behavior.

## 1.0.1

### Added

* The `release` workflow publishes the wheel and sdist to PyPI on a `v*` tag
  push. It reads a PyPI API token from the `PYPI_API_TOKEN` secret.
* The workflow stops before the build when the pushed tag does not match
  `version` in `pyproject.toml`, so an old version cannot reach PyPI.

### Changed

* `CONTRIBUTING.md` has a Release section: bump the version, push the tag,
  check that the tag matches the version, and set `PYPI_API_TOKEN`.

## 1.0.0

First public release.

### Added

* The code is an installable Python package, `felixdl`. Install it with
  `pip install felixdl`, or `pip install felixdl[server]` to run the API too.
* `felixdl.resolve()` and `felixdl.resolve_sync()` turn a page URL, slug or id
  into a `VideoInfo` object in your own code.
* `felixdl` console command: guided download plus `status`, `resolve`, `search`
  and `download`. Run `felixdl` with no command to start the guided flow, or
  `felixdl -h` for all options.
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
* `felixdl/cli.py`: `resolve`, `search`, `download` and `status`.
* `felixdl/ui.py`: a terminal UI template with banner, key/value block, table,
  progress bar, spinner and message helpers. No extra package. Colour follows
  `NO_COLOR` and `FORCE_COLOR`, and the box drawing falls back to ASCII.
* CLI faces: card and quality table on `resolve`, table on `search`, live bar
  with size and speed on `download`, and one clear line per error.
* Docker, docker compose, systemd unit and nginx example. The image runs as an
  unprivileged user (uid 10001), not as root. The container healthcheck still
  works.
* GitHub Actions workflow: install requirements, compile `felixdl` and `scripts`,
  then build the Docker image, start it, check it is not root and wait for
  `/healthz`.

### Changed

* The `app/` folder is now `felixdl/`. Start the API with
  `uvicorn felixdl.main:app`.
* The CLI and its UI helpers moved from `scripts/` into `felixdl/`. The old
  `python scripts/cli.py` command is gone; `felixdl` replaces it.
