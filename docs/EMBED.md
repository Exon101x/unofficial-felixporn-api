# Use felixdl inside your own code

`felixdl` does two jobs: it resolves a page to CDN links, and it moves the bytes.
You can use both without the HTTP server and without an API key.
`Api`, `Resolver`, `resolve()` and `resolve_sync()` call upstream directly;
they do not read `FELIX_API_KEY` or require `FELIX_API_KEYS`.

The examples below need only the base package:

```bash
pip install felixdl
```

FastAPI is not needed for anything on this page.

## One object for the whole job

`Api` keeps one HTTP connection and one resolve cache. Use it when you make more
than one call in async code:

```python
import asyncio
from felixdl import Api

async def main():
    async with Api() as api:
        info = await api.resolve("spilt-milk")
        print(info.title, info.available())
        done = await api.download(info, "clip.mp4", quality="1080")
        print(done.bytes, "bytes in", round(done.seconds, 1), "s")

asyncio.run(main())
```

```python
from felixdl import Api

api = Api()
try:
    info = api.resolve_sync("spilt-milk")
    done = api.download_sync(info, "clip.mp4", quality="1080")
    print(info.title, done.bytes)
finally:
    api.close()
```

`resolve_sync()`, `download_sync()` and `browse_sync()` are blocking methods
that use short-lived clients per operation. Use `async with` and the `await`
methods when you want to share a client and its cache across operations.
`resolve()` accepts a page URL, a slug or a numeric id. It accepts a
`VideoInfo` too, so you can resolve once and pass the result to `stream()` or
`download()`.

## Save a file

```python
import asyncio
from felixdl import Api

async def main():
    async with Api() as api:
        info = await api.resolve("spilt-milk")
        result = await api.download(
            info,
            "clip.mp4",
            quality="1080",                 # None picks the best quality
            limit=0,                        # 0 means the whole file
            progress=lambda got, total: print(got, total),
            resume=True,                    # continue a half-saved file
        )
        print(result.quality, result.bytes, result.complete)

asyncio.run(main())
```

`DownloadResult` fields:

| field | meaning |
|---|---|
| `path` | the file you asked for |
| `bytes` | size on disk after the call |
| `seconds` | time taken |
| `quality` | the label that was saved |
| `complete` | False when `limit` stopped the file short |
| `resumed` | True when the call appended to an old file |

## Read the bytes yourself

`stream(target, quality, offset=...)` yields `bytes` in chunks of `chunk_size`
(256 KiB by default). `offset` starts at a byte position. This is the hook for
object storage, a web response or a socket.

```python
import asyncio
from felixdl import Api

async def main():
    async with Api() as api:
        info = await api.resolve("spilt-milk")
        async for chunk in api.stream(info, offset=0, quality="720"):
            await my_storage.write(chunk)

asyncio.run(main())
```

## FastAPI route

```python
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from felixdl import Api

api = Api()          # one per process, made once

@asynccontextmanager
async def lifespan(_app):
    yield
    await api.aclose()

app = FastAPI(lifespan=lifespan)

@app.get("/video/{slug}")
async def video(slug: str, quality: str | None = None):
    info = await api.resolve(slug)
    return StreamingResponse(api.stream(info, quality), media_type="video/mp4")
```

## Flask route

A Flask request is sync, so save to a file and send that file. For a long video,
run the save in a worker and send the file later.

```python
import os
import tempfile

from flask import Flask, send_file

from felixdl import Api

app = Flask(__name__)

@app.get("/video/<slug>")
def video(slug: str):
    api = Api()
    try:
        info = api.resolve_sync(slug)
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as temp:
            path = temp.name
        api.download_sync(info, path, quality="720")
        response = send_file(path, mimetype="video/mp4")
        response.call_on_close(lambda: os.unlink(path))
        return response
    finally:
        api.close()
```

## Background worker

```python
from felixdl import Api

def save_all(slugs: list[str]) -> None:
    api = Api()
    try:
        for slug in slugs:
            info = api.resolve_sync(slug)
            api.download_sync(info, f"{info.slug}.mp4", quality="720")
    finally:
        api.close()
```

Each `*_sync` call opens and closes its own connection, so it is safe to call
from plain code in a loop. In async code use the `await` forms instead.

## Shared settings

`Api` reads `felixdl.config.settings`, the same as the server. There are no new
variables:

| variable | effect here |
|---|---|
| `FELIX_PROXY` | sends the page, ok.ru and CDN traffic through your proxy |
| `FELIX_BASE_URL` | the site to read |
| `FELIX_CONNECT_TIMEOUT`, `FELIX_READ_TIMEOUT` | network timeouts |
| `FELIX_RESOLVE_TTL`, `FELIX_MAX_CACHE` | how long and how many links stay cached |

API keys and the database are server things. `Api` does not use them.

## Things to know

* `import felixdl` does not import FastAPI. The base install is `httpx` and
  `cryptography` only.
* Cached links are dropped when they are close to their CDN expiry, so you never
  get a link that dies mid-stream.
* A dead CDN link gets one fresh resolve. If the second try also fails,
  `UpstreamError` is raised.
* `NotFound` means the id or slug has no video, or the video has no qualities.
* Calling `resolve_sync()` or `download_sync()` inside a running event loop
  raises `RuntimeError`. Use the `await` forms there.
* The direct CDN links carry the network address of the machine that resolved
  them. Keep one egress address while a link lives, as [DEPLOY.md](DEPLOY.md)
  explains.
