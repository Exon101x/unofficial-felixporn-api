#!/usr/bin/env python3
"""Colourful CLI for the FelixPorn Downloader API.

    python scripts/cli.py                 # guided: link, quality, download
    python scripts/cli.py status
    python scripts/cli.py resolve https://www.felixporn.com/video/spilt-milk/
    python scripts/cli.py search "milf" --limit 10
    python scripts/cli.py download spilt-milk -q 1080 -o spilt.mp4

Reads FELIX_API_URL (default http://127.0.0.1:8000) and FELIX_API_KEY.
The look and feel lives in scripts/ui.py; reuse it for other scripts.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from urllib.parse import urlparse

import httpx

try:  # works when run as `python scripts/cli.py`
    import tui
    import ui
except ImportError:  # pragma: no cover - imported as scripts.cli
    from . import tui, ui

API = os.environ.get("FELIX_API_URL", "http://127.0.0.1:8000").rstrip("/")
KEY = os.environ.get("FELIX_API_KEY", "")


def client() -> httpx.Client:
    headers = {"X-API-Key": KEY} if KEY else {}
    return httpx.Client(base_url=API, headers=headers, timeout=httpx.Timeout(60, read=300))


def path_of(url: str) -> str:
    """Keep only the path, so links work for any host."""
    parsed = urlparse(str(url))
    return parsed.path or str(url)


def die(message: str, hint: str = "") -> None:
    ui.fail(message)
    if hint:
        ui.hint("try", hint)
    raise SystemExit(1)


def explain(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return {
            401: ("API key refused", "export FELIX_API_KEY=YOUR_KEY"),
            404: ("not found", "check the url or slug"),
            429: ("rate limit hit", "wait a minute, or raise FELIX_RATE_LIMIT"),
            502: ("upstream refused", "see docs/TROUBLESHOOTING.md"),
        }.get(code, (f"HTTP {code}", ""))
    if isinstance(exc, httpx.ConnectError):
        return ("cannot reach the API", f"is it running on {API}?")
    if isinstance(exc, httpx.TimeoutException):
        return ("request timed out", "check the network or raise the timeout")
    return (str(exc) or exc.__class__.__name__, "")


def quality_rows(info: dict) -> list[list[str]]:
    rows = []
    items = info.get("qualities", [])
    for i, q in enumerate(items):
        best = "best" if i == len(items) - 1 else ""
        rows.append([q["label"], best, path_of(q["download_url"])])
    return rows


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def cmd_status(args: argparse.Namespace) -> None:
    with ui.spinner("checking server"), client() as c:
        r = c.get("/healthz")
        r.raise_for_status()
        data = r.json()

    state = str(data.get("status", "unknown"))
    shown = ui.paint(state, "green") if state == "ok" else ui.paint(state, "yellow")
    print()
    ui.kv([
        ("api", API),
        ("status", shown),
        ("cache", f"{data.get('cache_entries', 0)} entries"),
        ("keys", f"{data.get('keys', 0)}"),
    ])
    print()


def cmd_resolve(args: argparse.Namespace) -> None:
    with ui.spinner("resolving video"), client() as c:
        r = c.get("/api/resolve", params={"url": args.target})
        r.raise_for_status()
        data = r.json()

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return

    print()
    print("  " + ui.paint(data["title"], "bold"))
    ui.note(f"  {data['slug']}  ·  id {data['id']}")
    print()
    meta = [("page", data.get("page_url", ""))]
    if data.get("categories"):
        meta.append(("tags", ", ".join(data["categories"][:6])))
    if data.get("resolved_at"):
        meta.append(("resolved", time.strftime("%Y-%m-%d %H:%M",
                                              time.localtime(data["resolved_at"]))))
    ui.kv(meta)
    print()
    ui.table(["quality", "", "download path"], quality_rows(data),
             aligns=["r", "l", "l"])
    print()
    best = data["qualities"][-1]["label"]
    ui.hint("download", f"python scripts/cli.py download {data['slug']} -q {best}")
    print()


def cmd_search(args: argparse.Namespace) -> None:
    params: dict[str, object] = {"page": args.page}
    if args.query:
        params["q"] = args.query

    with ui.spinner("searching"), client() as c:
        r = c.get("/api/browse", params=params)
        r.raise_for_status()
        data = r.json()

    items = data.get("items", [])[: args.limit]
    if not items:
        ui.warn("no videos found")
        return

    what = f'"{args.query}"' if args.query else "latest"
    print()
    ui.table(
        ["#", "slug", "4k", "title"],
        [[str(i + 1), it["slug"], it.get("badge") or "", it.get("title", "")]
         for i, it in enumerate(items)],
        aligns=["r", "l", "c", "l"],
        title=f"{what}  ·  page {data.get('page', args.page)}  ·  "
              f"{data.get('count', len(items))} items",
    )
    print()
    shown = len(items)
    ui.note(f"  showing {shown} of {data.get('count', shown)}  ·  "
            f"next page: --page {int(data.get('page', args.page)) + 1}")
    print()


def pick_quality(info: dict, wanted: str | None) -> dict:
    items = info.get("qualities", [])
    if not items:
        die("this video has no qualities", "check the page in a browser")
    if wanted:
        for q in items:
            if str(q["label"]) == str(wanted):
                return q
        labels = ", ".join(q["label"] for q in items)
        die(f"quality {wanted} is not offered", f"available: {labels}")
    return items[-1]


def fetch_info(target: str) -> dict:
    """Resolve one video. Raises on a bad target or a network fault."""
    with client() as c:
        r = c.get("/api/resolve", params={"url": target})
        r.raise_for_status()
        return r.json()


def save_video(info: dict, quality: str, out: str, limit: int = 0) -> tuple[int, float]:
    """Download one quality to `out`. Returns (bytes on disk, seconds)."""
    pick = pick_quality(info, quality)
    started = time.time()
    with client() as c, c.stream("GET", path_of(pick["download_url"])) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length") or 0)
        with open(out, "wb") as fh, ui.progress(total=total, label="download") as p:
            for chunk in resp.iter_bytes(256 * 1024):
                fh.write(chunk)
                p.update(len(chunk))
                if limit and fh.tell() >= limit:
                    ui.warn("stopped early: --limit reached, file is partial")
                    break
    return os.path.getsize(out), max(time.time() - started, 0.001)


def cmd_download(args: argparse.Namespace) -> None:
    with ui.spinner("resolving video"), client() as c:
        r = c.get("/api/resolve", params={"url": args.target})
        r.raise_for_status()
        info = r.json()
    pick = pick_quality(info, args.quality)
    out = args.output or f"{info['slug']}-{pick['label']}.mp4"

    print()
    print("  " + ui.paint(info["title"], "bold"))
    ui.note(f"  {pick['label']}p  ·  saving to {out}")
    print()

    try:
        size, took = save_video(info, pick["label"], out, args.limit)
    except Exception as exc:  # network and disk errors get one clear line
        die(*explain(exc))

    print()
    ui.ok(f"saved {ui.paint(out, 'bold')}  {ui.paint(ui.human_size(size), 'cyan')}  "
          f"in {took:.1f}s  ({ui.human_size(size / took)}/s)")
    print()


def cmd_guide(args: argparse.Namespace) -> None:
    """Guided flow: paste a link, pick a quality, download."""
    tui.wizard(fetch_info, save_video, explain, API)


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="cli.py",
        description="FelixPorn Downloader API client",
        epilog="example:  python scripts/cli.py resolve spilt-milk",
    )
    ap.add_argument("--no-color", action="store_true", help="plain output")
    ap.add_argument("--url", dest="api", default=None, help="API base url")
    sub = ap.add_subparsers(dest="cmd")

    def common(p: argparse.ArgumentParser) -> None:
        # global flags also work after the subcommand
        p.add_argument("--no-color", action="store_true", default=argparse.SUPPRESS,
                       help="plain output")
        p.add_argument("--url", dest="api", default=argparse.SUPPRESS,
                       help="API base url")

    p = sub.add_parser("guide", help="guided download: link, quality, file")
    common(p)
    p.set_defaults(func=cmd_guide)

    p = sub.add_parser("status", help="server health from /healthz")
    common(p)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("resolve", help="video to links")
    p.add_argument("target", help="page url, slug or id")
    p.add_argument("--json", action="store_true", help="raw JSON, safe to pipe")
    common(p)
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("search", help="latest videos or a search")
    p.add_argument("query", nargs="?", default=None)
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--limit", type=int, default=20, help="rows to show")
    common(p)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("download", help="download one quality")
    p.add_argument("target", help="page url, slug or id")
    p.add_argument("-q", "--quality", default=None, help="480, 720, 1080, ...")
    p.add_argument("-o", "--output", default=None)
    p.add_argument("--limit", type=int, default=0, help="stop after N bytes")
    common(p)
    p.set_defaults(func=cmd_download)
    return ap


def main(argv: list[str] | None = None) -> int:
    global API
    ap = build_parser()
    args = ap.parse_args(argv)
    if getattr(args, "no_color", False):
        ui.disable_color()
    if getattr(args, "api", None):
        API = args.api.rstrip("/")

    if args.cmd is None:
        args.cmd = "guide"
        args.func = cmd_guide

    if not KEY and args.cmd != "status":
        ui.warn("FELIX_API_KEY is not set")

    if args.cmd not in ("download", "guide") and not getattr(args, "json", False):
        ui.banner("FELIXPORN API", "cli", [f"api   {API}", "range-aware stream helpers"])

    try:
        args.func(args)
    except SystemExit:
        raise
    except Exception as exc:  # one clean line, no traceback for users
        die(*explain(exc))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print()
        ui.warn("stopped")
        raise SystemExit(130)
