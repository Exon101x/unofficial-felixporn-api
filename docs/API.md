# API reference

Base URL: your server, for example `http://localhost:8000`. This page covers the
HTTP endpoints only. For the terminal client, see [CLI.md](CLI.md).

## Auth

Every `/api/...` endpoint needs a key. Send it one of these ways:

| way | example |
|---|---|
| header (preferred) | `X-API-Key: YOUR_KEY` |
| query string | `?key=YOUR_KEY` or `?api_key=YOUR_KEY` |
| bearer | `Authorization: Bearer YOUR_KEY` |
| browser session | sign in at `/ui`; the UI uses an HttpOnly session cookie |

`/`, `/healthz`, `/docs` and the browser page `/ui` do not require a key.
`POST /ui/session` validates the submitted key and sets a browser-session cookie;
`DELETE /ui/session` signs out. The session cookie also authenticates API requests
made by the browser UI. Use HTTPS when exposing the UI beyond localhost.

The server reads accepted keys from `FELIX_API_KEYS`, a comma-separated
environment variable. Query-string keys can be disabled with
`FELIX_ALLOW_QUERY_KEY=0`; prefer the header because URLs can be recorded in
browser history and server logs.

Examples use `$KEY` as a shell variable; set it to an accepted server key before
running them.

## Errors

All errors look like `{"detail": "..."}`.

| code | meaning |
|---|---|
| `400` | bad identifier or body, for example `/api/stream/notanid.mp4` |
| `401` | missing or wrong API key |
| `404` | no such video, or the quality is not offered |
| `429` | metadata rate limit hit (default 120 per key per minute) |
| `416` | requested byte range is not satisfiable |
| `502` | upstream refused: blocked IP, dead link, proxy error, changed markup |
| `422` | required query parameter or request body has the wrong shape |

The metadata rate limit applies to resolve and browse requests. Byte-stream
requests are authenticated but are not subject to that per-minute limit.

## `GET /api/resolve`

Turn a page, slug or numeric id into links.

| param | required | meaning |
|---|---|---|
| `url` | yes | page URL, `/video/<slug>/`, a slug, or a numeric id |

```bash
curl -s -H "X-API-Key: $KEY" \
  "http://localhost:8000/api/resolve?url=https://www.felixporn.com/video/spilt-milk/"
```

Response fields:

| field | meaning |
|---|---|
| `id`, `slug`, `title`, `page_url` | video identity |
| `thumbnail`, `description`, `categories`, `tags` | metadata, may be empty |
| `resolved_at` | unix time of the resolve |
| `qualities[]` | one entry per quality, best last |
| `qualities[].label` and `height` | for example `1080` / `1080` |
| `qualities[].stream_url` | bytes through this server, Range supported |
| `qualities[].download_url` | same bytes as an attachment |
| `qualities[].direct` | the raw CDN link, tied to the resolving IP |
| `qualities[].direct_expires_at` | unix time when the direct link dies |

When upstream supplies an expiry, links are cached for up to six hours by
default (or longer if `FELIX_RESOLVE_TTL` is higher), with a 10-minute safety
margin before the earliest link expiry. If upstream supplies no expiry,
`FELIX_RESOLVE_TTL` is used as the fallback cache duration. A cache hit avoids
another upstream resolve.

## `POST /api/resolve/batch`

```bash
curl -s -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"urls":["spilt-milk","5947"]}' \
  http://localhost:8000/api/resolve/batch
```

The response contains one result per accepted URL:
`{url, ok: true, ...}` or `{url, ok: false, error}`. The list is limited to
`FELIX_MAX_BATCH` (20 by default), with up to five URLs resolved concurrently.

## `GET /api/browse`

| param | default | meaning |
|---|---|---|
| `page` | `1` | 1 to 50 |
| `q` | none | search term; words are joined with `-` |

Returns `{ok, page, query, count, items[]}`. Each item has `slug`, `title`,
`page_url`, `thumbnail` and `badge`.

## `GET /api/stream/<id>-<quality>.mp4`

Pipe the bytes. `Range` and `HEAD` work, so players can seek and downloads can resume.

```bash
curl -s -H "X-API-Key: $KEY" -H "Range: bytes=0-1048575" \
  -o head.bin http://localhost:8000/api/stream/5947-720.mp4
# HTTP/1.1 206 Partial Content
# content-range: bytes 0-1048575/491382770
```

* Leave out the quality (`/api/stream/5947.mp4`) to use the best available one.
* Override the path quality with `?quality=1080`.
* The identifier must be a numeric video ID, optionally followed by a numeric
  quality such as `5947-720`.
* If the requested range is outside the resource, the upstream `416 Range Not
  Satisfiable` response and its `Content-Range: bytes */<size>` header are
  forwarded.

## `GET /api/download/<id>-<quality>.mp4`

Same bytes, with `Content-Disposition: attachment` and the name
`<Title>-<id>-<quality>.mp4`.

## `GET /healthz`

No auth. Returns `{status, cache_entries, keys}`.

## Browser interface

Open `/ui`, sign in with an API key, then paste a page URL, slug or numeric ID.
The key is held in an HttpOnly, SameSite=Strict cookie for the browser session;
sign out to clear it. Video playback and downloads use the same authenticated
session, so query-string keys are not needed.

## Client examples

Python:

```python
import requests

BASE, KEY = "http://localhost:8000", "YOUR_KEY"
response = requests.get(
    f"{BASE}/api/resolve",
    params={"url": "spilt-milk"},
    headers={"X-API-Key": KEY},
)
response.raise_for_status()
info = response.json()

best = info["qualities"][-1]
with requests.get(best["stream_url"], headers={"X-API-Key": KEY}, stream=True) as r:
    r.raise_for_status()
    with open("out.mp4", "wb") as fh:
        for chunk in r.iter_content(1 << 20):
            fh.write(chunk)
```

Node:

```js
const BASE = "http://localhost:8000";
const KEY = "YOUR_KEY";

const info = await fetch(`${BASE}/api/resolve?url=spilt-milk`, {
  headers: { "X-API-Key": KEY },
}).then((r) => {
  if (!r.ok) throw new Error(`Resolve failed: HTTP ${r.status}`);
  return r.json();
});

const res = await fetch(info.qualities.at(-1).stream_url, { headers: { "X-API-Key": KEY } });
if (!res.ok) throw new Error(`Download failed: HTTP ${res.status}`);
const buf = Buffer.from(await res.arrayBuffer());
require("fs").writeFileSync("out.mp4", buf);
```

For a terminal client, see [CLI.md](CLI.md).
