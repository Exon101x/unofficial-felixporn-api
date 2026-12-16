# Documentation index

Use this index to find the guide for your task. Read the caution page before
running or sharing the service.

| page | what it covers | read it when |
|---|---|---|
| [CAUTION.md](CAUTION.md) | lawful use, adults only, site rules, keys, proxies | before the first run |
| [Browser UI](API.md#browser-interface) (`/ui`) | resolve, play and download from a browser | you want a browser workflow |
| [API.md](API.md) | endpoints, auth, status codes, response fields | you call the API |
| [EMBED.md](EMBED.md) | use the resolver directly from another Python project | you do not want to deploy the server |
| [CLI.md](CLI.md) | commands, flags and examples for the terminal client | you prefer the terminal |
| [EMBED.md](EMBED.md) | use the resolver and the downloader inside your own Python code | you build your own app on it |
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
2. Follow the [README quick start](../README.md#installation).
3. Use the browser at `/ui`, follow [API.md](API.md), try the [CLI](CLI.md), or embed the library with [EMBED.md](EMBED.md).
4. For a server deployment, follow [DEPLOY.md](DEPLOY.md).
5. If something fails, check [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Checks

```bash
.venv/bin/python -m compileall -q felixdl scripts
.venv/bin/python -m unittest discover -s tests -v
```

These are the compile and unit-test checks used by CI. The optional
`.venv/bin/python scripts/selftest.py` also contacts the live site, ok.ru and the
CDN; it requires outbound network access.
