# API reference

Base URL: your server, for example `http://localhost:8000`.

## Auth

Every endpoint except `/`, `/healthz` and `/docs` needs a key. Send it one of three ways:

| way | example |
|---|---|
| header (preferred) | `X-API-Key: YOUR_KEY` |
| query string | `?key=YOUR_KEY` or `?api_key=YOUR_KEY` |
| bearer | `Authorization: Bearer YOUR_KEY` |

Missing or wrong key gives `401`.

## Errors

All errors look like `{"detail": "..."}`.

| code | meaning |
|---|---|
| `400` | bad identifier or body, for example `/api/stream/notanid.mp4` |
| `401` | missing or wrong API key |
| `404` | no such video, or the quality is not offered |
| `429` | metadata rate limit hit (default 120 per key per minute) |
| `502` | upstream refused: blocked IP, dead link, proxy error, changed markup |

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

Links are cached. A second call for the same video is fast and does not touch the site.

## `POST /api/resolve/batch`

```bash
curl -s -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"urls":["spilt-milk","5947"]}' \
  http://localhost:8000/api/resolve/batch
```

One entry per URL: `{url, ok: true, ...}` or `{url, ok: false, error}`. The list is cut
to `FELIX_MAX_BATCH` (20 by default) and up to 5 resolve at the same time.

## `GET /api/browse`

| param | default | meaning |
|---|---|---|
| `page` | `1` | 1 to 50 |
| `q` | none | search term; words are joined with `-` |

Returns `{ok, page, query, count, items[]}`. Each item has `slug`, `title`, `page_url`,
`thumbnail` and `badge`.

## `GET /api/stream/<id>-<quality>.mp4`

Pipe the bytes. `Range` and `HEAD` work, so players can seek and downloads can resume.

```bash
curl -s -H "X-API-Key: $KEY" -H "Range: bytes=0-1048575" \
  -o head.bin http://localhost:8000/api/stream/5947-720.mp4
# HTTP/1.1 206 Partial Content
# content-range: bytes 0-1048575/491382770
```

* Leave out the quality (`/api/stream/5947.mp4`) and you get the best one.
* Override with `?quality=1080`.
* The identifier must be `<digits>` or `<digits>-<144..2160>`.

## `GET /api/download/<id>-<quality>.mp4`

Same bytes, with `Content-Disposition: attachment` and the name
`<Title>-<id>-<quality>.mp4`.

## `GET /healthz`

No auth. Returns `{status, cache_entries, keys}`.

## Client examples

Python:

```python
import requests

BASE, KEY = "http://localhost:8000", "YOUR_KEY"
info = requests.get(f"{BASE}/api/resolve", params={"url": "spilt-milk"},
                    headers={"X-API-Key": KEY}).json()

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
}).then((r) => r.json());

const res = await fetch(info.qualities.at(-1).stream_url, { headers: { "X-API-Key": KEY } });
const buf = Buffer.from(await res.arrayBuffer());
require("fs").writeFileSync("out.mp4", buf);
```

Command line:

```bash
export FELIX_API_URL=http://localhost:8000 FELIX_API_KEY=YOUR_KEY
python scripts/cli.py status
python scripts/cli.py resolve spilt-milk
python scripts/cli.py search yoga --limit 10
python scripts/cli.py download spilt-milk -q 1080 -o spilt.mp4
```

`status` reads `/healthz` and needs no key:

```text
  api          http://127.0.0.1:3000
  status       ok
  cache        3 entries
  keys         1
```

`resolve` shows a card and a quality table:

```text
╭────────────────────────────────────────────────────────────╮
│ FELIXPORN API  cli                                         │
│ api   http://127.0.0.1:3000                                │
│ range-aware stream helpers                                 │
╰────────────────────────────────────────────────────────────╯
  › resolving video

  Yoga Fuck With A View
  yoga-fuck-with-a-view  ·  id 9242

  page      https://www.felixporn.com/video/yoga-fuck-with-a-view/
  tags      4K, Big Tits, Latina
  resolved  2026-12-12 07:48

╭─────────┬──────┬─────────────────────────────╮
│ quality │      │ download path               │
├─────────┼──────┼─────────────────────────────┤
│     480 │      │ /api/download/9242-480.mp4  │
│     720 │      │ /api/download/9242-720.mp4  │
│    1080 │      │ /api/download/9242-1080.mp4 │
│    1440 │      │ /api/download/9242-1440.mp4 │
│    2160 │ best │ /api/download/9242-2160.mp4 │
╰─────────┴──────┴─────────────────────────────╯
```

`download` shows one live line: a bar, the size and the speed. It picks the best
quality when `-q` is missing.

Flags: `--no-color` and `--url` work before or after the subcommand, `--json` on
`resolve` gives raw output. `--limit N` on `download` stops after N bytes, which
is handy for a quick test.

The look lives in `scripts/ui.py`. It needs no extra package and has a banner,
key/value block, table, progress bar, spinner and message helpers:

```python
import ui

ui.banner("MY TOOL", "does one thing")
ui.kv([("host", "127.0.0.1"), ("port", "8000")])
ui.table(["name", "size"], [["a.mp4", "12 MB"]])
ui.ok("done")
```

Colour is on only for a terminal. `NO_COLOR=1` turns it off, `FORCE_COLOR=1`
turns it on. Box drawing falls back to ASCII when the terminal cannot show it.
