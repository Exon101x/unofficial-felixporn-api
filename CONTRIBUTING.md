# Contributing

Small, focused changes are welcome.

## Set up

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
sed -i "s/change-me-please/$(openssl rand -hex 24)/" .env
./start.sh                     # reads .env, builds .venv, listens on :8000
```

Without `start.sh`:

```bash
export FELIX_API_KEYS=$(openssl rand -hex 24)
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Check before you push

```bash
python -m compileall -q app scripts     # what CI runs
.venv/bin/python scripts/selftest.py    # full flow against the live site
```

`selftest.py` needs network. It prints one line per check and exits on the first
failure.

## Where things live

| file | job |
|---|---|
| `app/main.py` | routes, cache keys, the Range pipe, proxy warnings |
| `app/resolver.py` | page fetch, encrypted payload, ok.ru lookup, listing parser |
| `app/security.py` | API keys and the per-key rate limit |
| `app/cache.py` | TTL + LRU cache |
| `app/config.py` | every environment setting |

## Rules of thumb

* Keep the upstream in one place: `app/resolver.py`.
* Do not close the shared HTTP client on a retry. Other requests may be streaming
  through it. Clear the cookies instead (`reset_session`).
* A dead upstream link must cost one retry, not a `500`.
* Never log a proxy URL or an API key. Warnings print the host and the port only.
* When you change behaviour, update `README.md` and the matching page in `docs/`.

## Pull requests

1. One topic per pull request.
2. Say what broke and how you tested it.
3. Keep the diff small; do not reformat files you did not touch.
4. Wait for the `ci` check to pass.

This is a scraping front-end. Upstream markup changes often, so a resolver fix
needs a note about the page shape it targets.
