# Documentation

Start here, then open the page you need.

| page | what it covers | read it when |
|---|---|---|
| [CAUTION.md](CAUTION.md) | lawful use, adults only, site rules, keys, proxies | before the first run |
| Browser UI (`/ui`) | resolve, play and download from a browser | you want the simplest workflow |
| [API.md](API.md) | endpoints, auth, status codes, response fields | you call the API |
| [CLI.md](CLI.md) | commands, flags and sample screens of the terminal client | you prefer the terminal |
| [DEPLOY.md](DEPLOY.md) | Docker, systemd, nginx, outbound proxy, sizing | you put it on a server |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | each error message and its fix | something returns an error |

Also at the repo root:

| file | what it covers |
|---|---|
| [README.md](../README.md) | what the project does, quick start, settings, proxy warnings |
| [CONTRIBUTING.md](../CONTRIBUTING.md) | setup, checks before a push, pull request rules |
| [CHANGELOG.md](../CHANGELOG.md) | release history |

## Where to begin

1. Read [CAUTION.md](CAUTION.md).
2. Follow the quick start in the [README](../README.md).
3. Open `/ui` for the browser workflow, call one video with [API.md](API.md), or use [CLI.md](CLI.md).
4. Put it on a server with [DEPLOY.md](DEPLOY.md).
5. If a call fails, open [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Checks

```bash
python -m compileall -q felixdl scripts # syntax, same as CI
.venv/bin/python scripts/selftest.py    # full flow against the live site
```
