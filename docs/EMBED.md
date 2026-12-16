# Use Felixdl inside another project

Install the resolver package in the project that needs it:

```bash
pip install felixdl
```

`Api` calls the upstream site directly. It does not start a Felixdl server and
does not require `FELIX_API_KEY` or `FELIX_API_KEYS`. `FELIX_PROXY`,
`FELIX_BASE_URL` and the timeout/cache settings are shared with the server.

## Async usage

Reuse one `Api` instance to share its HTTP client and resolve cache:

```python
import asyncio
from felixdl import Api

async def main():
    async with Api() as api:
        info = await api.resolve("spilt-milk")
        print(info.title, info.available())

        listing = await api.browse(page=1, query="example")
        print(listing["count"])

        result = await api.download(info, "video.mp4", quality="720")
        print(result.to_dict())

asyncio.run(main())
```

`Api.stream()` yields byte chunks and supports a starting byte offset:

```python
async with Api() as api:
    async for chunk in api.stream("spilt-milk", quality="720"):
        consume(chunk)
```

Pass `offset=N` to resume from byte `N`; the upstream must honor the range
request. `Api.download()` can instead manage the output file, report progress,
limit bytes written, or resume an existing file:

```python
async with Api() as api:
    result = await api.download(
        "spilt-milk",
        "video.mp4",
        quality="720",
        resume=True,
        progress=lambda received, total: print(received, total),
    )
```

## Blocking usage

```python
from felixdl import Api

with Api() as api:
    info = api.resolve_sync("spilt-milk")
    result = api.download_sync(info, "video.mp4", quality="720")
```

The blocking methods create and close a short-lived event loop. Inside async
code, use the `await` methods instead; calling a blocking method from a running
event loop raises `RuntimeError`.

The lower-level `Resolver` and top-level `resolve()` / `resolve_sync()` helpers
remain available when only metadata resolution is needed. The HTTP CLI and
`async_batch_download()` are server clients and still require a running server
and its API key.
