# Command-line client

The `felixdl` command talks to a running FelixPorn API server. Install the
client with `pip install felixdl`; install `felixdl[server]` only if you also
want to run the API from the package.

Set the client URL and key in the process environment:

```bash
export FELIX_API_URL=http://127.0.0.1:8000
export FELIX_API_KEY=YOUR_SERVER_KEY
```

`FELIX_API_KEY` must match one of the server's `FELIX_API_KEYS`. The CLI does
not load `.env` automatically. `FELIX_API_URL` defaults to
`http://127.0.0.1:8000`. You can also pass `--url` to a command to override the
base URL.

Run `felixdl` with no subcommand to start the guided flow. Use
`felixdl --help` or `felixdl <command> --help` for all options.

## Commands

```bash
felixdl status
felixdl resolve spilt-milk
felixdl resolve spilt-milk --json
felixdl search "search words" --page 1 --limit 10
felixdl search                     # latest videos
felixdl download spilt-milk -q 1080 -o video.mp4
felixdl queue spilt-milk 5947 another-video -q 720 -d downloads
felixdl download spilt-milk        # best available quality and default filename
```

`status` checks `/healthz` and does not need a key. The other commands require
`FELIX_API_KEY`. `resolve` prints available qualities; `--json` writes the raw
response. `search` lists latest videos when no query is supplied.

`queue` downloads each target (sequentially by default), shows per-file
progress, retries transient network/upstream errors, and continues after a
failed target. It returns a failing exit status if any item failed. Use
`--concurrency N` to download several at once and `--retries N` to change the
retry count.

## Download limits

`download` accepts `--limit N` to stop after at most `N` bytes:

```bash
felixdl download spilt-milk -q 720 --limit 1048576 -o sample.mp4
```

The resulting file is marked partial when the limit cuts the download short.
The default (`0`) does not limit the download; negative values are rejected.
If `-q` is omitted, the client chooses the best available quality.

Global options such as `--no-color` and `--url` can be placed before or after a
subcommand.

## Async Python download queue

The package exports a helper for scripts that need concurrent, retrying
downloads:

```python
import asyncio
from felixdl import async_batch_download

results = asyncio.run(
    async_batch_download(
        ["spilt-milk", "5947"],
        api_url="http://localhost:8000",
        api_key="YOUR_KEY",
        output_dir="downloads",
        concurrency=2,
        retries=2,
    )
)
for result in results:
    print(result)
```

The helper returns one result per input in input order. Failed targets include
an `error`; successful results include the saved `path`, byte count and attempt
count. It writes through a temporary file and renames only after a completed
download.

See the [README](../README.md) for installation and the [API reference](API.md)
for server endpoints.
