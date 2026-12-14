# CLI

The terminal client is the `felixdl` command. Start the API first, then run
`felixdl` for the guided download. Other commands: `status`, `resolve`,
`search`, `download`.

Install with `pip install felixdl`. See the [README](../README.md) for settings.

`felixdl download` accepts `--limit N` to stop after at most `N` bytes:

```bash
felixdl download spilt-milk -q 720 --limit 1048576 -o sample.mp4
```

The resulting file is marked partial when the download was cut short. The
default (`0`) does not limit the download; negative values are rejected.
