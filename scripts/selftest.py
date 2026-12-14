"""Self-test: runs the whole API in-process against the real upstream.

    python scripts/selftest.py [--url spilt-milk]

Covers: auth, resolve, the encrypted `generate_mp4` payload (decrypt + ok.ru lookup +
a Range on the direct link), a full Range round trip through /api/stream (first bytes,
seek, last bytes, HEAD size), stale-link recovery, batch, browse and the legacy path.

Exits non-zero on the first failed assertion.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import base64
import hashlib
import json
import os
import sys
import time

import httpx

sys.path.insert(0, ".")

from felixdl import main as api                         # noqa: E402
from felixdl.resolver import NotFound, Quality, _GEN_MP4, kvs_decrypt  # noqa: E402

KEY = "selftest-key"
api.settings.api_keys = [KEY]
HEAD = {"X-API-Key": KEY}

passed = 0


def ok(label: str, condition: bool, detail: str = "") -> None:
    global passed
    if not condition:
        print(f"  FAIL  {label} {detail}")
        raise SystemExit(1)
    passed += 1
    print(f"  ok    {label}{(' - ' + detail) if detail else ''}")


def _make_payload(plain: str, key: str) -> str:
    """Build a `generate_mp4` blob the way the site does (AES-256-CBC + PBKDF2)."""
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    salt, iv = os.urandom(32), os.urandom(16)
    derived = hashlib.pbkdf2_hmac("sha512", key.encode(), salt, 999, 32)
    pad = padding.PKCS7(128).padder()
    body = pad.update(plain.encode()) + pad.finalize()
    enc = Cipher(algorithms.AES(derived), modes.CBC(iv)).encryptor()
    blob = enc.update(body) + enc.finalize()
    return base64.b64encode(
        json.dumps(
            {
                "ciphertext": base64.b64encode(blob).decode(),
                "iv": iv.hex(),
                "salt": salt.hex(),
                "iterations": 999,
            }
        ).encode()
    ).decode()


def check_crypto() -> None:
    """Offline round-trip of the encrypted-payload decoder."""
    print("crypto")
    plain, key = "-s-testtokenABC123", "SelftestKey123"
    blob = _make_payload(plain, key)
    ok("payload decrypts back to plaintext", kvs_decrypt(blob, key) == plain, kvs_decrypt(blob, key)[:40])
    try:
        wrong = kvs_decrypt(blob, "OtherKey456")
    except Exception:  # decrypting with the wrong key usually breaks UTF-8
        wrong = None
    ok("wrong key does not return plaintext", wrong != plain, "rejected" if wrong is None else "garbage")
    try:
        kvs_decrypt("not-base64-json", key)
        ok("bad payload raises", False)
    except Exception as exc:  # UpstreamError
        ok("bad payload raises a clear error", "payload" in str(exc).lower(), type(exc).__name__)


async def check_encrypted_path(target: str) -> None:
    """Live check: page carries generate_mp4, it decrypts, and ok.ru mints a playable link."""
    print("encrypted player payload")
    page_url, page = await api.resolver.fetch_page(target)
    gen = _GEN_MP4.search(page)
    ok("page carries generate_mp4(...)", gen is not None, page_url)
    if gen is None:
        print("  skip  site is back on the plaintext token path")
        return

    blob, key, ids, vid = gen.groups()
    ok("payload has ids and video id", bool(ids) and vid.isdigit(), f"ids={len(ids.split(','))} vid={vid}")
    token = kvs_decrypt(blob, key)
    ok("blob decrypts to a session token", bool(token) and " " not in token, token[:12] + "...")

    quals = await api.resolver._ok_ru_qualities(blob, key, ids, vid)
    ok("ok.ru returns qualities", len(quals) >= 1, f"{[q.label for q in quals]}")
    best = quals[-1]
    ok("every quality has a direct mp4 link", all(str(q.cdn_url).startswith("http") for q in quals), best.label)
    ok("best quality is 1080p or higher", (best.height or 0) >= 1080, f"{best.height}")
    ok("link carries an expiry", best.expires_at is not None and best.expires_at > time.time(), str(best.expires_at))

    client = await api.resolver.client()
    r = await client.get(best.cdn_url, headers={"Range": "bytes=0-1023", "Accept-Encoding": "identity"})
    ok("direct ok.ru link answers Range with 206", r.status_code == 206, str(r.status_code))
    ok("direct link returns video bytes", r.content[4:8] == b"ftyp", str(r.content[:12]))


async def run(target: str) -> None:
    check_crypto()
    transport = httpx.ASGITransport(app=api.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=180) as c:
        print("health")
        r = await c.get("/healthz")
        ok("healthz is 200", r.status_code == 200, r.text)

        print("auth")
        r = await c.get("/api/resolve", params={"url": target})
        ok("missing key rejected", r.status_code == 401)
        r = await c.get("/api/resolve", params={"url": target}, headers={"X-API-Key": "wrong"})
        ok("wrong key rejected", r.status_code == 401)

        print("resolve")
        r = await c.get("/api/resolve", params={"url": target}, headers=HEAD)
        ok("resolve is 200", r.status_code == 200, r.text[:120])
        data = r.json()
        ok("has title", bool(data.get("title")), data.get("title", ""))
        ok("has qualities", len(data["qualities"]) > 0, f"{[q['label'] for q in data['qualities']]}")
        first = data["qualities"][0]
        ok("has proxy url", first["stream_url"].endswith(".mp4"), first["stream_url"])
        ok("has direct cdn url", str(first.get("direct", "")).startswith("http"), str(first.get("direct"))[:40])
        ident = first["stream_url"].rsplit("/", 1)[-1]
        vid = data["id"]

        print("bad input")
        r = await c.get("/api/resolve", params={"url": "this-does-not-exist-zzz9"}, headers=HEAD)
        ok("unknown video -> 404", r.status_code == 404, str(r.status_code))
        r = await c.get("/api/stream/notanid.mp4", headers=HEAD)
        ok("bad ident -> 400", r.status_code == 400, str(r.status_code))
        r = await c.get(f"/api/stream/{vid}-1234.mp4", headers=HEAD)
        ok("unknown quality -> 404", r.status_code == 404, str(r.status_code))

        print("encrypted path result")
        heights = [q["height"] for q in data["qualities"] if q.get("height")]
        ok("qualities are sorted ascending", heights == sorted(heights), str(heights))
        ok("labels match heights", all(str(q["label"]) == str(q["height"]) for q in data["qualities"] if q.get("height")), str([q["label"] for q in data["qualities"]]))
        ok("direct links point at the ok.ru CDN",
           any("vkuser.net" in str(q.get("direct", "")) or "okcdn.ru" in str(q.get("direct", "")) for q in data["qualities"]),
           str(data["qualities"][0].get("direct"))[:60])
        ok("expiry is in the future", all((q.get("direct_expires_at") or 0) > time.time() for q in data["qualities"]), str(data["qualities"][0].get("direct_expires_at")))

        await check_encrypted_path(target)

        print("stream")
        r = await c.get(f"/api/stream/{ident}", headers={**HEAD, "Range": "bytes=0-131071"})
        ok("range request -> 206", r.status_code == 206, str(r.status_code))
        ok("video/mp4", r.headers.get("content-type", "").startswith("video/mp4"), r.headers.get("content-type", ""))
        ok("mp4 magic bytes", r.content[4:8] == b"ftyp", str(r.content[:12]))
        ok("content-range set", "bytes 0-131071/" in r.headers.get("content-range", ""), r.headers.get("content-range", ""))
        ok("body length matches the range", len(r.content) == 131072, str(len(r.content)))

        total = int(r.headers.get("content-range", "0-0/0").rsplit("/", 1)[-1] or 0)
        ok("content-range carries a total size", total > 1024, str(total))

        r = await c.get(f"/api/stream/{ident}", headers={**HEAD, "Range": "bytes=2000000-2001023"})
        ok("seek works", r.status_code == 206 and len(r.content) == 1024, f"{r.status_code}/{len(r.content)}")
        ok("seek reports the same total", r.headers.get("content-range", "").endswith(f"/{total}"), r.headers.get("content-range", ""))

        tail_start = max(0, total - 1024)
        r = await c.get(f"/api/stream/{ident}", headers={**HEAD, "Range": f"bytes={tail_start}-{total - 1}"})
        ok("last kilobyte is served", r.status_code == 206 and len(r.content) == 1024, f"{r.status_code}/{len(r.content)}")
        ok("last range starts where asked", r.headers.get("content-range", "").startswith(f"bytes {tail_start}-"), r.headers.get("content-range", ""))

        r = await c.head(f"/api/stream/{ident}", headers=HEAD)
        ok("HEAD ok", r.status_code == 200 and int(r.headers.get("content-length", 0)) > 0, r.headers.get("content-length", ""))
        ok("HEAD size matches the ranged total", int(r.headers.get("content-length", 0)) == total, f"{r.headers.get('content-length')} vs {total}")

        r = await c.get(f"/api/download/{ident}", headers={**HEAD, "Range": "bytes=0-1023"})
        ok("download is attachment", "attachment" in r.headers.get("content-disposition", ""), r.headers.get("content-disposition", ""))

        print("stale-token recovery")
        stale = await api.cache.get(f"id:{vid}")
        if stale is not None:
            broken = dataclasses.replace(
                stale,
                qualities=[
                    Quality(label=q.label, height=q.height, signed_url=q.signed_url,
                            cdn_url="https://vd435.okcdn.ru/?expires=1&bogus=1", expires_at=time.time() + 3600)
                    for q in stale.qualities
                ],
            )
            await api.cache.set(f"id:{vid}", broken, 600)
            r = await c.get(f"/api/stream/{ident}", headers={**HEAD, "Range": "bytes=0-4095"})
            ok("recovers from dead CDN link", r.status_code == 206, str(r.status_code))
        else:
            ok("stale-token test skipped (no cache)", True)

        print("batch")
        r = await c.post("/api/resolve/batch", json={"urls": [target, vid]}, headers=HEAD)
        ok("batch 200", r.status_code == 200, r.text[:120])
        body = r.json()
        ok("batch resolved 2", body.get("count") == 2 and all(x["ok"] for x in body["results"]), str(body.get("count")))

        print("browse")
        r = await c.get("/api/browse", params={"page": 1}, headers=HEAD)
        ok("browse 200", r.status_code == 200)
        ok("browse has items", len(r.json().get("items", [])) > 5, str(len(r.json().get("items", []))))

        print("legacy token path")
        try:
            await api.resolver._signed_qualities({})
            ok("empty flashvars raises NotFound", False)
        except NotFound:
            ok("empty flashvars raises NotFound", True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="spilt-milk")
    args = ap.parse_args()
    print(f"selftest against upstream, target={args.url}")
    asyncio.run(run(args.url))
    print(f"\nALL PASSED ({passed} checks)")
