#!/usr/bin/env python3
"""Small CLI for the API.

    python scripts/cli.py resolve https://www.felixporn.com/video/spilt-milk/
    python scripts/cli.py search "milf"
    python scripts/cli.py download spilt-milk -q 1080 -o spilt.mp4

Reads FELIX_API_URL (default http://127.0.0.1:8000) and FELIX_API_KEY.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import httpx

API = os.environ.get("FELIX_API_URL", "http://127.0.0.1:8000").rstrip("/")
KEY = os.environ.get("FELIX_API_KEY", "")


def client() -> httpx.Client:
    headers = {"X-API-Key": KEY} if KEY else {}
    return httpx.Client(base_url=API, headers=headers, timeout=httpx.Timeout(30, read=300))


def cmd_resolve(args: argparse.Namespace) -> None:
    with client() as c:
        r = c.get("/api/resolve", params={"url": args.target})
        r.raise_for_status()
        data = r.json()
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    print(f"{data['title']}  (id {data['id']})")
    if data.get("categories"):
        print("categories:", ", ".join(data["categories"][:8]))
    print("page:", data["page_url"])
    for q in data["qualities"]:
        print(f"  {q['label']:>5}  stream={q['stream_url']}")


def cmd_search(args: argparse.Namespace) -> None:
    with client() as c:
        r = c.get("/api/browse", params={"page": args.page, "q": args.query})
        r.raise_for_status()
        data = r.json()
    for it in data.get("items", []):
        print(f"{it['slug']:<45} {it.get('badge') or '':<4} {it['title'][:60]}")


def cmd_download(args: argparse.Namespace) -> None:
    ident = args.target
    with client() as c:
        if not ident[0].isdigit():
            r = c.get("/api/resolve", params={"url": ident})
            r.raise_for_status()
            info = r.json()
            if args.quality:
                pick = next((q for q in info["qualities"] if q["label"] == str(args.quality)), None)
                if pick is None:
                    labels = ", ".join(q["label"] for q in info["qualities"])
                    raise SystemExit(f"quality {args.quality} is not offered; available: {labels}")
            else:
                pick = info["qualities"][-1]
            ident = pick["stream_url"].rsplit("/", 1)[-1]
        url = f"/api/download/{ident}"
        with c.stream("GET", url) as resp:
            resp.raise_for_status()
            out = args.output or ident
            total = int(resp.headers.get("content-length") or 0)
            done = 0
            last_pct = -1
            with open(out, "wb") as fh:
                for chunk in resp.iter_bytes(256 * 1024):
                    fh.write(chunk)
                    done += len(chunk)
                    if total:
                        pct = done * 100 // total
                        if pct != last_pct:
                            last_pct = pct
                            print(f"\r{pct:3d}%  {done/1048576:.1f} MB", end="", flush=True)
            print(f"\nsaved -> {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description="FelixPorn Downloader API CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("resolve", help="resolve a video to links")
    p.add_argument("target")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("search", help="latest / search")
    p.add_argument("query", nargs="?", default=None)
    p.add_argument("--page", type=int, default=1)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("download", help="download through the proxy")
    p.add_argument("target")
    p.add_argument("-q", "--quality", default=None)
    p.add_argument("-o", "--output", default=None)
    p.set_defaults(func=cmd_download)

    args = ap.parse_args()
    if not KEY:
        print("note: FELIX_API_KEY is not set", file=sys.stderr)
    args.func(args)


if __name__ == "__main__":
    main()
