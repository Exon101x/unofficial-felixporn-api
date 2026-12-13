# CLI

`scripts/cli.py` is a small terminal client for the API. It uses `httpx`, which
the API already needs, and the look comes from `scripts/ui.py`.

## Guided mode

Run it with no command:

```bash
python scripts/cli.py
```

It asks for a link, then shows the qualities. Use the arrow keys to move, Enter
to pick, or press a number. The best quality is already selected. Then press
Enter to keep the suggested file name, and the bar starts.

```text
╭───────────────���────────────────────────────────────────────╮
│ FELIXPORN API  download wizard                             │
│ api   http://127.0.0.1:8000                                │
│ range-aware stream helpers                                 │
╰────────────────────────────────────────────────────────────╯

  Paste a link, a slug or an id. Press Enter on an empty line to quit.

  ? video link  spilt-milk

  Spilt Milk
  spilt-milk  ·  id 5947  ·  4K, Big Tits

  Choose a quality
  › 1   480p
    2   720p
    3  1080p
    4  2160p   best
  up/down move · 1-4 pick · Enter pick · q back
```

After the save it asks `Download another video?`. Answer `y` to go back to the
link prompt. An empty link, `q` or Ctrl+C leaves.

## Setup

```bash
export FELIX_API_URL=http://localhost:8000
export FELIX_API_KEY=YOUR_KEY
```

Run it from the repo root: `python scripts/cli.py <command>`.

## Commands

| command | job |
|---|---|
| `guide` (or no command) | guided flow: paste a link, pick a quality, download |
| `status` | reads `/healthz`: status, cache entries, keys. No key needed |
| `resolve <page or slug or id>` | shows the title, tags and a quality table |
| `search [query]` | latest videos, or a search, one page at a time |
| `download <page or slug or id>` | saves one quality through the server |

## Flags

| flag | command | job |
|---|---|---|
| `-q`, `--quality` | `download` | `480`, `720`, `1080`, ... best is the default |
| `-o`, `--output` | `download` | file name |
| `--limit N` | `download` | stop after N bytes, for a quick test |
| `--json` | `resolve` | raw JSON, safe to pipe |
| `--page N` | `search` | page number |
| `--limit N` | `search` | rows to show, default 20 |
| `--no-color` | all | plain output |
| `--url URL` | all | API base url, wins over `FELIX_API_URL` |

`--no-color` and `--url` work before or after the command.

## Examples

```bash
python scripts/cli.py
python scripts/cli.py status
python scripts/cli.py resolve spilt-milk
python scripts/cli.py resolve https://www.felixporn.com/video/spilt-milk/ --json
python scripts/cli.py search yoga --limit 10
python scripts/cli.py download spilt-milk -q 1080 -o spilt.mp4
python scripts/cli.py status --url http://192.168.1.10:8000
```

## Sample screens

`status` reads `/healthz` and needs no key:

```text
  api          http://127.0.0.1:8000
  status       ok
  cache        3 entries
  keys         1
```

`resolve` shows a card and a quality table:

```text
╭────────────────────────────────────────────────────────────╮
│ FELIXPORN API  cli                                         │
│ api   http://127.0.0.1:8000                                │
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

## Other scripts

* `scripts/selftest.py` runs 46 checks against the live site.
* `scripts/ui.py` holds the banner, table, progress bar and message helpers.
  Import it in your own scripts; it needs no extra package.
* `scripts/tui.py` holds the guided flow: the link prompt, the quality menu and
  the final questions.
