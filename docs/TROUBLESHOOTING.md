# Troubleshooting

Start by checking whether the server is healthy, then inspect the service logs
and try one authenticated request:

```bash
curl --fail --silent --show-error http://localhost:8000/healthz
curl --silent --show-error -H "X-API-Key: $KEY" \
  "http://localhost:8000/api/resolve?url=spilt-milk"
```

For Docker, view logs with `docker compose logs -f felixdl`. The API key must be
one of the values in `FELIX_API_KEYS`.

## Resolve fails

| detail in the response | cause | fix |
|---|---|---|
| `invalid or missing API key` (`401`) | no key, or the key has a typo | send `X-API-Key` with a key from `FELIX_API_KEYS` |
| `rate limit exceeded` (`429`) | the per-key metadata request limit was reached | wait for the window to pass, reduce request volume, or adjust `FELIX_RATE_LIMIT` if you administer the server |
| `no such video` (`404`) | wrong slug or id | check the page URL in a browser |
| `ok.ru refused the lookup: IP_BLOCKED ...` | the upstream refused the request from this network | respect upstream restrictions; see [DEPLOY.md](DEPLOY.md) for permitted proxy configuration |
| `ok.ru has no stream for video ...` | the site has no mirror for this video | try another video |
| `encrypted path failed ... plaintext path failed ...` | both link paths failed | read the two messages: they name the real cause |
| `FELIX_PROXY refused the request (407 ...)` | the proxy rejected the login, or the account ended | check the proxy URL, the password and the account |
| `page fetch failed: HTTP 5xx` | the site is down or refused the request | retry later; follow upstream rules and network-provider terms |
| `422` validation error | a required parameter is missing or malformed | check the endpoint's parameters and request body in [API.md](API.md) |

## Stream fails

| symptom | cause | fix |
|---|---|---|
| `502` on the first call, then `200` on retry | the cached CDN link was dead | nothing, the service already re-resolves once |
| `502 upstream sent 'text/html' instead of a video` | the CDN answered a dead link with an error page | retry; if it stays, the video is gone |
| `404` for `1234` quality | that quality is not offered | use a label from `/api/resolve` |
| `400` for the identifier | the name is not `<id>-<quality>.mp4` | copy `stream_url` from `/api/resolve` |
| `416 Range Not Satisfiable` | the requested byte range is outside the video | request a range within the resource size; check `Content-Range: bytes */<size>` |
| playback starts, then stops | the client lost the link, or the server restarted | retry the request; direct links can expire |

## After changing configuration

Restart the service after changing environment variables. For Docker Compose,
recreate the container with `docker compose up -d --force-recreate`; for
systemd, run `sudo systemctl restart felixdl`. If you are running the launcher
manually, stop it and start it again with `bash ./start.sh`.

## Proxy warnings at boot

See [DEPLOY.md](DEPLOY.md#startup-warnings) for warning meanings and
configuration checks.

## CI

`.github/workflows/ci.yml` installs `requirements.txt`, compiles `felixdl` and
`scripts`, runs the unit tests, and builds and starts the Docker image.

Run the compile and unit tests locally:

```bash
.venv/bin/python -m compileall -q felixdl scripts
.venv/bin/python -m unittest discover -s tests -v
```

## Live upstream check

```bash
.venv/bin/python scripts/selftest.py
```

This exits on the first failure and prints one line per check. It needs outbound
network access to the site, ok.ru and the CDN; upstream availability can affect
the result.
