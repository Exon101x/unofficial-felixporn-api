# Troubleshooting

Start with the log and with one manual call:

```bash
curl -s -H "X-API-Key: $KEY" "http://localhost:8000/api/resolve?url=spilt-milk" | head -c 400
```

## Resolve fails

| detail in the response | cause | fix |
|---|---|---|
| `invalid or missing API key` (`401`) | no key, or the key has a typo | send `X-API-Key` with a key from `FELIX_API_KEYS` |
| `rate limit exceeded` (`429`) | more than `FELIX_RATE_LIMIT` metadata calls in a minute for one key | wait, raise the limit, or use a second key |
| `no such video` (`404`) | wrong slug or id | check the page URL in a browser |
| `ok.ru refused the lookup: IP_BLOCKED ...` | ok.ru blocks the exit IP | set `FELIX_PROXY` with a sticky session, or move the server |
| `ok.ru has no stream for video ...` | the site has no mirror for this video | try another video |
| `encrypted path failed ... plaintext path failed ...` | both link paths failed | read the two messages: they name the real cause |
| `FELIX_PROXY refused the request (407 ...)` | the proxy rejected the login, or the account ended | check the proxy URL, the password and the account |
| `page fetch failed: HTTP 5xx` | the site is down or the IP is blocked | retry later, or use a proxy |

## Stream fails

| symptom | cause | fix |
|---|---|---|
| `502` on the first call, then `200` on retry | the cached CDN link was dead | nothing, the service already re-resolves once |
| `502 upstream sent 'text/html' instead of a video` | the CDN answered a dead link with an error page | retry; if it stays, the video is gone |
| `404` for `1234` quality | that quality is not offered | use a label from `/api/resolve` |
| `400` for the identifier | the name is not `<id>-<quality>.mp4` | copy `stream_url` from `/api/resolve` |
| `416 Range Not Satisfiable` | the requested byte range is outside the video | request a range within the resource size; check `Content-Range: bytes */<size>` |
| playback starts, then stops | the client lost the link, or the server restarted | start the range again; links live for hours |

## Proxy warnings at boot

See the table in the README. A warning never stops the server.

## CI

`.github/workflows/ci.yml` installs `requirements.txt` and runs `compileall` on
`felixdl` and `scripts`. A red check means a Python file has a syntax error.

Run the same check before you push:

```bash
python -m compileall -q felixdl scripts
```

## Full check against the live site

```bash
.venv/bin/python scripts/selftest.py
```

It exits on the first failure and prints one line per check. It needs outbound
network to the site, to ok.ru and to the CDN.
