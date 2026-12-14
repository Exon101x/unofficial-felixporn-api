# Contributing

Small, focused changes are welcome.

## Set up

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
sed -i "s/^FELIX_API_KEYS=.*/FELIX_API_KEYS=$(openssl rand -hex 24)/" .env
chmod 600 .env
bash ./start.sh                # reads .env and listens on :8000
```

The generated server key is configured as `FELIX_API_KEYS`. For the CLI, set
`FELIX_API_KEY` to the same value and optionally set `FELIX_API_URL`. The CLI
does not load `.env` automatically.

To start the API without the launcher:

```bash
export FELIX_API_KEYS=$(openssl rand -hex 24)
.venv/bin/uvicorn felixdl.main:app --host 0.0.0.0 --port 8000
```

## Check before you push

```bash
.venv/bin/python -m compileall -q felixdl scripts
.venv/bin/python -m unittest discover -s tests -v
```

CI runs the compile and unit-test commands above. The optional
`.venv/bin/python scripts/selftest.py` exercises the live upstream and needs
outbound network access; it prints one line per check and exits on the first
failure.

## Where things live

| file | job |
|---|---|
| `felixdl/main.py` | routes, cache keys, the Range pipe, proxy warnings |
| `felixdl/resolver.py` | page fetch, encrypted payload, ok.ru lookup, listing parser |
| `felixdl/security.py` | API keys and the per-key rate limit |
| `felixdl/cache.py` | TTL + LRU cache |
| `felixdl/config.py` | every environment setting |

## Rules of thumb

* Keep the upstream in one place: `felixdl/resolver.py`.
* Do not close the shared HTTP client on a retry. Other requests may be streaming
  through it. Clear the cookies instead (`reset_session`).
* A stale upstream link gets one retry; a persistent upstream failure should be
  reported clearly.
* Never log a proxy URL or an API key. Warnings print the host and the port only.
* When behavior changes, update `README.md` and the relevant page in `docs/`.

## Release

1. Bump `version` in `pyproject.toml` and add a `CHANGELOG.md` entry.
2. Commit and push a tag that matches the version, for example `v1.0.1`.
3. The `release` workflow builds the wheel and sdist, checks them, attaches them
   to the GitHub release and publishes them to PyPI.

The tag must match the version exactly: tag `v1.0.1` for version `1.0.1`. The
workflow stops when they differ, so an old version cannot reach PyPI.

The repo needs the `PYPI_API_TOKEN` secret before a release can publish.

## Pull requests

1. One topic per pull request.
2. Say what broke and how you tested it.
3. Keep the diff small; do not reformat files you did not touch.
4. Wait for the `ci` check to pass.

This is a scraping front-end. Upstream markup changes often, so a resolver fix
needs a note about the page shape it targets.
