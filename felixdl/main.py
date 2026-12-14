"""felixporn downloader API - FastAPI app.

Endpoints
  GET  /healthz                       no auth
  GET  /api/resolve?url=...           metadata + quality list (+ proxy & direct links)
  POST /api/resolve/batch             up to FELIX_MAX_BATCH urls at once
  GET  /api/browse?page=&q=           latest videos / search
  GET  /api/stream/<id>-<q>.mp4       byte pipe, Range aware (inline)
  GET  /api/download/<id>-<q>.mp4     same, as attachment
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import urllib.parse
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from .cache import TTLCache
from .config import settings
from .resolver import NotFound, Resolver, UpstreamError, VideoInfo, _normalise_target
from .security import all_keys, match_key, require_key, require_key_stream
from .web import UI_HTML

resolver = Resolver()
cache = TTLCache(settings.max_cache_entries)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    log = logging.getLogger("uvicorn.error")
    for message in proxy_warnings():
        log.warning(message)
    problem = await proxy_reachable()
    if problem:
        log.warning(problem)
    yield
    await resolver.aclose()


app = FastAPI(
    title="FelixPorn Downloader API",
    version="1.0.0",
    description=(
        "Resolve felixporn videos to CDN links and stream/download them through a proxy. "
        "Send your key as `X-API-Key` header, or `?key=` for browser/download-manager use."
    ),
    lifespan=lifespan,
)


@app.exception_handler(httpx.ProxyError)
async def _proxy_error(request: Request, exc: httpx.ProxyError) -> JSONResponse:
    return JSONResponse(
        status_code=502,
        content={"detail": f"outbound proxy error: {exc}. Check FELIX_PROXY and its credentials."},
    )


@app.exception_handler(httpx.HTTPError)
async def _upstream_network_error(request: Request, exc: httpx.HTTPError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": f"upstream network error: {exc}"})

_stream_sem = asyncio.Semaphore(settings.max_streams)

IDENT_RE = re.compile(r"^(?P<id>\d+)(?:-(?P<q>\d{3,4}))?(?:\.mp4)?$")

STREAM_HEADERS = (
    "content-type",
    "content-length",
    "content-range",
    "accept-ranges",
    "last-modified",
    "etag",
    "x-delivery-type",
)


def _cache_ttl(info: VideoInfo) -> float | None:
    expiries = [q.expires_at for q in info.qualities if q.expires_at is not None]
    if not expiries:
        return float(settings.resolve_ttl)
    remaining = min(expiries) - time.time()
    # keep a safety margin so we never hand out a link that dies mid-stream
    if remaining <= 600:
        return None
    # never cache past the CDN expiry; FELIX_RESOLVE_TTL above 6h is honoured
    cap = max(float(settings.resolve_ttl), 6 * 3600)
    return min(remaining - 600.0, cap)


# one resolve per video at a time: parallel callers wait instead of refetching
_resolve_locks: dict[str, asyncio.Lock] = {}
_resolve_locks_guard = asyncio.Lock()


async def _resolve_lock(key: str) -> asyncio.Lock:
    async with _resolve_locks_guard:
        if len(_resolve_locks) > 512:
            for dead in [k for k, lock in _resolve_locks.items() if not lock.locked()]:
                _resolve_locks.pop(dead, None)
        lock = _resolve_locks.get(key)
        if lock is None:
            lock = _resolve_locks[key] = asyncio.Lock()
        return lock


async def _cache_lookup(target: str, key: str) -> VideoInfo | None:
    # a numeric id is cached under id:<n> when the video was resolved by slug,
    # so a stream request does not trigger a second full resolve
    probe = [f"id:{target.strip()}"] if target.strip().isdigit() else []
    for probe_key in [*probe, key]:
        hit = await cache.get(probe_key)
        if hit is not None:
            return hit
    return None


async def get_info(target: str, *, force: bool = False) -> VideoInfo:
    key = "v:" + _normalise_target(target)
    if not force:
        hit = await _cache_lookup(target, key)
        if hit is not None:
            return hit

    lock = await _resolve_lock(key)
    async with lock:
        # a caller that waited here may find the result already cached
        if not force:
            hit = await _cache_lookup(target, key)
            if hit is not None:
                return hit
        info = await resolver.resolve(target)
        ttl = _cache_ttl(info)
        cache_keys = [key, f"id:{info.id}"]
        if info.slug:
            cache_keys.append(f"v:/video/{info.slug}/")
        if ttl is None:
            await asyncio.gather(*(cache.drop(cache_key) for cache_key in cache_keys))
        else:
            await asyncio.gather(*(cache.set(cache_key, info, ttl) for cache_key in cache_keys))
        return info


_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:]+(?:\[[0-9A-Fa-f:]+\])?$")


def _public_base(request: Request) -> str:
    if settings.public_base_url:
        return settings.public_base_url
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).lower()
    if proto not in ("http", "https"):
        proto = request.url.scheme
    host = request.headers.get("host") or request.url.netloc
    # a spoofed Host header must not become part of the links we hand out
    if not _HOST_RE.match(host):
        host = request.url.netloc
    return f"{proto}://{host}"


def _safe_filename(name: str, fallback: str) -> str:
    name = re.sub(r"[^\w\s\-.()\[\]]+", "", name, flags=re.UNICODE).strip()
    name = re.sub(r"\s+", "_", name)
    return (name or fallback)[:120]


# meta routes


@app.get("/", include_in_schema=False)
async def root() -> dict[str, Any]:
    return {
        "name": "FelixPorn Downloader API",
        "version": app.version,
        "docs": "/docs",
        "health": "/healthz",
        "endpoints": [
            "GET /api/resolve?url=<video page | slug | id>",
            "POST /api/resolve/batch {urls:[...]}",
            "GET /api/browse?page=1&q=optional",
            "GET /api/stream/<id>-<quality>.mp4  (Range supported)",
            "GET /api/download/<id>-<quality>.mp4",
            "GET /ui  (browser interface)",
        ],
        "auth": "X-API-Key header, or ?key= / ?api_key= query, or Authorization: Bearer",
    }


@app.get("/ui", include_in_schema=False, response_class=HTMLResponse)
async def browser_ui() -> HTMLResponse:
    return HTMLResponse(UI_HTML)


@app.get("/ui/session", include_in_schema=False)
async def browser_session(_key: str = Depends(require_key_stream)) -> dict[str, bool]:
    return {"ok": True}


@app.post("/ui/session", include_in_schema=False)
async def create_browser_session(
    request: Request,
    payload: dict[str, str],
) -> JSONResponse:
    matched = match_key(payload.get("api_key"))
    if not matched:
        raise HTTPException(status_code=401, detail="invalid or missing API key")
    response = JSONResponse({"ok": True})
    response.set_cookie(
        "felix_api_key",
        matched,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path="/",
    )
    return response


@app.delete("/ui/session", include_in_schema=False, response_model=None)
async def delete_browser_session(request: Request) -> Response:
    response = Response(status_code=204)
    response.delete_cookie(
        "felix_api_key",
        path="/",
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
    )
    return response


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, Any]:
    return {"status": "ok", "cache_entries": await cache.size(), "keys": len(all_keys())}


@app.get("/api/resolve", summary="Resolve a video page to CDN links + proxy links")
async def api_resolve(
    request: Request,
    url: str = Query(..., description="page URL, /video/slug/, slug, or numeric id"),
    _key: str = Depends(require_key),
) -> JSONResponse:
    try:
        info = await get_info(url)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return JSONResponse({"ok": True, **info.to_dict(_public_base(request))})


@app.post("/api/resolve/batch", summary="Resolve several videos in parallel")
async def api_resolve_batch(
    request: Request,
    payload: dict[str, Any],
    _key: str = Depends(require_key),
) -> JSONResponse:
    urls = payload.get("urls") or []
    if not isinstance(urls, list) or not urls:
        raise HTTPException(status_code=400, detail="body must be {\"urls\": [\"...\"]}")
    urls = urls[: settings.max_batch]
    base = _public_base(request)
    gate = asyncio.Semaphore(5)

    async def one(u: str) -> dict[str, Any]:
        async with gate:
            try:
                info = await get_info(str(u))
                return {"url": u, "ok": True, **info.to_dict(base)}
            except (NotFound, UpstreamError) as exc:
                return {"url": u, "ok": False, "error": str(exc)}
            except Exception as exc:  # noqa: BLE001 - report, don't kill the batch
                return {"url": u, "ok": False, "error": f"{type(exc).__name__}: {exc}"}

    results = await asyncio.gather(*(one(str(u)) for u in urls))
    return JSONResponse({"ok": True, "count": len(results), "results": results})


@app.get("/api/browse", summary="Latest videos or a search")
async def api_browse(
    page: int = Query(1, ge=1, le=50),
    q: str | None = Query(None, description="search term"),
    _key: str = Depends(require_key),
) -> JSONResponse:
    try:
        data = await resolver.browse(page=page, query=q)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return JSONResponse({"ok": True, **data})


# byte routes


def _parse_ident(ident: str) -> tuple[str, str | None]:
    m = IDENT_RE.match(ident)
    if not m:
        raise HTTPException(status_code=400, detail="expected <id>-<quality>.mp4, e.g. 5947-720.mp4")
    return m.group("id"), m.group("q")


async def _open_upstream(video_id: str, quality: str | None, range_header: str | None, head: bool) -> tuple[httpx.Response, VideoInfo]:
    """Resolve + open the CDN stream, retrying once with a fresh token."""
    last: Exception | None = None
    for attempt in (1, 2):
        info = await get_info(video_id, force=attempt > 1)
        q = info.pick(quality)
        if not q.cdn_url:
            last = UpstreamError("no CDN link for this quality")
            continue
        client = await resolver.client()
        headers = {
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "Referer": settings.base_url + "/",
        }
        if range_header:
            headers["Range"] = range_header
        req = client.build_request("HEAD" if head else "GET", q.cdn_url, headers=headers)
        resp = await client.send(req, stream=True, follow_redirects=True)
        # An unsatisfiable client Range is a valid response, not evidence that
        # the signed CDN link is stale.
        if resp.status_code == 416:
            return resp, info
        if resp.status_code >= 400:
            await resp.aclose()
            # a dead CDN link can answer 400/403/404/410: resolve once more and retry
            retryable = 400 <= resp.status_code < 500 and resp.status_code not in (401, 407, 429)
            if retryable and attempt == 1:
                last = UpstreamError(f"CDN rejected link (HTTP {resp.status_code})")
                continue
            raise UpstreamError(f"upstream returned HTTP {resp.status_code}")
        if resp.status_code not in (200, 206):
            await resp.aclose()
            raise UpstreamError(f"upstream returned HTTP {resp.status_code}")
        ctype = resp.headers.get("content-type", "").lower()
        if ctype and not (ctype.startswith("video/") or ctype.startswith("application/octet-stream")):
            await resp.aclose()
            # some CDNs answer a dead link with 200 + an HTML error page
            if attempt == 1:
                last = UpstreamError(f"CDN sent {ctype!r} instead of a video")
                continue
            raise UpstreamError(f"upstream sent {ctype!r} instead of a video")
        return resp, info
    raise UpstreamError(f"stream unavailable: {last}")


async def _pipe(ident: str, request: Request, quality_override: str | None, attachment: bool) -> Response:
    video_id, quality = _parse_ident(ident)
    quality = quality_override or quality
    head = request.method.upper() == "HEAD"
    range_header = request.headers.get("range")

    await _stream_sem.acquire()
    released = False

    def release_slot() -> None:
        """Give the stream slot back. Safe to call more than once."""
        nonlocal released
        if released:
            return
        released = True
        _stream_sem.release()

    try:
        upstream, info = await _open_upstream(video_id, quality, range_header, head)
    except NotFound as exc:
        release_slot()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UpstreamError as exc:
        release_slot()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except BaseException:
        # also covers CancelledError when the client goes away mid-open
        release_slot()
        raise

    headers: dict[str, str] = {}
    for h in STREAM_HEADERS:
        v = upstream.headers.get(h)
        if v:
            headers[h] = v
    headers.setdefault("accept-ranges", "bytes")
    headers.setdefault("content-type", "video/mp4")
    filename = f"{_safe_filename(info.title, 'video')}-{info.id}-{quality or 'best'}.mp4"
    if attachment:
        headers["content-disposition"] = f'attachment; filename="{filename}"'
    else:
        headers["content-disposition"] = f'inline; filename="{filename}"'
    # a cached CDN link is valid for hours; let players resume cheaply.
    # `private` keeps a shared proxy from serving these bytes to another client.
    headers["cache-control"] = "private, max-age=3600"

    if head:
        await upstream.aclose()
        release_slot()
        return Response(status_code=upstream.status_code, headers=headers)

    async def body() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream.aiter_bytes(64 * 1024):
                yield chunk
        finally:
            await upstream.aclose()
            release_slot()

    return StreamingResponse(
        body(),
        status_code=upstream.status_code,
        headers=headers,
        media_type=headers.get("content-type", "video/mp4"),
        # a body that never starts must not hold the slot: the task runs on close too
        background=BackgroundTask(release_slot),
    )


@app.api_route("/api/stream/{ident}", methods=["GET", "HEAD"], summary="Proxy stream (Range aware)")
async def api_stream(
    ident: str,
    request: Request,
    quality: str | None = Query(None, description="override quality, e.g. 1080"),
    _key: str = Depends(require_key_stream),
) -> Response:
    return await _pipe(ident, request, quality, attachment=False)


@app.api_route("/api/download/{ident}", methods=["GET", "HEAD"], summary="Proxy download (attachment)")
async def api_download(
    ident: str,
    request: Request,
    quality: str | None = Query(None),
    _key: str = Depends(require_key_stream),
) -> Response:
    return await _pipe(ident, request, quality, attachment=True)


PROXY_TIMEOUT = 3.0


def proxy_warnings(raw: str | None = None) -> list[str]:
    """Check the shape of FELIX_PROXY without touching the network.

    Covers a bad scheme, a missing or invalid port, a missing host, and a rotating
    (non sticky) username. ok.ru links carry `srcIp=`, so a rotating exit IP mints a
    link that dies on the next request.
    """
    raw = settings.outbound_proxy if raw is None else raw
    if not raw:
        return []
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError as exc:
        return [f"FELIX_PROXY is not a valid URL ({exc}). Continuing without a working proxy."]

    out: list[str] = []
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        out.append(
            f"FELIX_PROXY scheme is {scheme or '(none)'!r}: only http:// and https:// proxies are "
            "supported. The upstream will fail with 502. Continuing anyway."
        )
    if not parts.hostname:
        out.append("FELIX_PROXY has no host name. The upstream will fail with 502. Continuing anyway.")

    port: int | None = None
    try:
        port = parts.port
    except ValueError:
        out.append(
            "FELIX_PROXY port is not a valid TCP port (1-65535). "
            "The upstream will fail with 502. Continuing anyway."
        )
    else:
        if port is None:
            out.append(
                "FELIX_PROXY has no port (expected host:port). The upstream will fail with 502. "
                "Continuing anyway."
            )
        elif not 1 <= port <= 65535:
            out.append(f"FELIX_PROXY port {port} is outside 1-65535. The upstream will fail with 502. Continuing anyway.")

    user = parts.username or ""
    if "-session-" not in user.lower():
        hint = " looks like a rotating proxy" if "rotate" in user.lower() else " has no sticky session marker"
        out.append(
            f"FELIX_PROXY username{hint}. The ok.ru links are locked to the IP that resolved them "
            "(srcIp=), so they will fail once the exit IP changes. Use a sticky session "
            "(a username that contains '-session-'). Continuing anyway."
        )
    return out


async def proxy_reachable(raw: str | None = None, timeout: float = PROXY_TIMEOUT) -> str | None:
    """Open a TCP connection to the proxy. Returns a warning, never raises."""
    raw = settings.outbound_proxy if raw is None else raw
    if not raw:
        return None
    try:
        parts = urllib.parse.urlsplit(raw)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None  # shape problems are already reported by proxy_warnings()
    if not host or port is None or (parts.scheme or "").lower() not in ("http", "https"):
        return None
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout)
    except (OSError, asyncio.TimeoutError) as exc:
        return (
            f"FELIX_PROXY {host}:{port} is not reachable as an HTTP proxy "
            f"({type(exc).__name__}: {exc}). Resolution and streaming will fail with 502. Continuing anyway."
        )
    writer.close()
    try:
        await writer.wait_closed()
    except Exception:  # noqa: BLE001 - closing is best effort
        pass
    return None
