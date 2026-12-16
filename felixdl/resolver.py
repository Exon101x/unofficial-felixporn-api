"""Upstream resolution for felixporn.

Two ways upstream hands out playable links.

A. Encrypted player payload (current markup)
   The page calls `generate_mp4(<blob>, <key>, <ids>, <video id>)`. The blob is
   AES-256-CBC (PBKDF2-SHA512, 999 rounds) and decrypts to an ok.ru session key.
   GET api.ok.ru with that key -> JSON with the real MP4 links (ud/quad/full/720/480).
   The `get_stream/...mp4?md5=..&timestamp=..` links in the same page are decoys and
   answer `error 1` for everyone.

B. Plaintext signed token (older markup)
   flashvars holds a signed /get_stream/<id>-<height>.mp4?md5=..&timestamp=.. URL per
   quality; GET it without following redirects -> 302 to a CDN URL with its own expiry.

The CDN URL is the thing we actually stream. Resolving it on the server (and caching
the result) is what keeps client IPs out of the picture. Note that the ok.ru links
carry a `srcIp=` stamp, so the resolving server must keep **one** egress IP while the
link lives (use a sticky outbound proxy, not a rotating one).
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import html as htmllib
import json
import re
import urllib.parse
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import settings

QUALITY_FIELDS = (
    ("video_url", "video_url_text"),
    ("video_alt_url", "video_alt_url_text"),
    ("video_alt_url2", "video_alt_url2_text"),
)

_FLASHVARS = re.compile(r"var\s+flashvars\s*=\s*\{(.*?)\}\;", re.S)
_PAIR = re.compile(r"(\w+)\s*:\s*'((?:[^'\\]|\\.)*)'")
_CANONICAL = re.compile(r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"', re.I)
_OG = re.compile(r'<meta[^>]+property="og:(title|image|description)"[^>]+content="([^"]*)"', re.I)
_THUMB = re.compile(r'<meta[^>]+(?:property|name)="twitter:image"[^>]+content="([^"]+)"', re.I)
_CARD_TAG = re.compile(r"<a[^>]+class=\"thumb[^\"]*\"[^>]*>", re.I)
_ATTR = re.compile(r'([\w:-]+)=(?:"([^"]*)"|\'([^\']*)\')')

# encrypted player payload (path A)
_GEN_MP4 = re.compile(r"generate_mp4\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'\s*\)")
_OK_API = (
    "https://api.ok.ru/fb.do?application_key=CBAFJIICABABABABA"
    "&fields=video.url_tiny%2Cvideo.url_low%2Cvideo.url_high%2Cvideo.url_medium"
    "%2Cvideo.url_quadhd%2Cvideo.url_mobile%2Cvideo.url_ultrahd%2Cvideo.url_fullhd%2C"
    "&method=video.get&format=json&session_key="
)
# ok.ru format key -> (label, height); best first
_OK_QUALITIES = (
    ("url_ultrahd", "2160", 2160),
    ("url_quadhd", "1440", 1440),
    ("url_fullhd", "1080", 1080),
    ("url_high", "720", 720),
    ("url_medium", "480", 480),
    ("url_low", "360", 360),
    ("url_mobile", "240", 240),
    ("url_tiny", "144", 144),
)
_MAX_KDF_ITERATIONS = 100_000


def _unpad(raw: bytes) -> bytes:
    if raw and 1 <= raw[-1] <= 16 and raw.endswith(bytes([raw[-1]]) * raw[-1]):
        return raw[:-raw[-1]]
    return raw.rstrip(b"\x00")


def kvs_decrypt(payload: str, key: str) -> str:
    """Decrypt a `generate_mp4` payload: AES-256-CBC + PBKDF2-SHA512."""
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError as exc:  # pragma: no cover - install hint
        raise UpstreamError(
            "encrypted player payload needs the 'cryptography' package (pip install cryptography)"
        ) from exc
    try:
        data = json.loads(base64.b64decode(payload, validate=True))
        salt = bytes.fromhex(data["salt"])
        iv = bytes.fromhex(data["iv"])
        blob = base64.b64decode(data["ciphertext"], validate=True)
        rounds = int(data.get("iterations", 999))
        if not 1 <= rounds <= _MAX_KDF_ITERATIONS:
            raise ValueError(f"iterations must be between 1 and {_MAX_KDF_ITERATIONS}")
        if not salt:
            raise ValueError("salt must not be empty")
        if len(salt) > 1024:
            raise ValueError("salt is too large")
        if len(iv) != 16:
            raise ValueError("iv must be exactly 16 bytes")
        if not blob or len(blob) % 16:
            raise ValueError("ciphertext must contain complete AES blocks")
    except (binascii.Error, ValueError, KeyError, TypeError) as exc:
        raise UpstreamError(f"cannot read encrypted player payload: {exc}") from exc
    try:
        derived = hashlib.pbkdf2_hmac("sha512", key.encode(), salt, rounds, 32)
        dec = Cipher(algorithms.AES(derived), modes.CBC(iv)).decryptor()
        raw = dec.update(blob) + dec.finalize()
    except (ValueError, TypeError) as exc:
        raise UpstreamError(f"cannot decrypt player payload: {exc}") from exc
    try:
        return _unpad(raw).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UpstreamError("cannot decrypt player payload") from exc


class UpstreamError(RuntimeError):
    """Upstream refused us (bad token, gone, blocked)."""


class NotFound(UpstreamError):
    """No such video / no playable qualities."""


@dataclass
class Quality:
    label: str
    height: int | None
    signed_url: str
    cdn_url: str | None = None
    expires_at: float | None = None


@dataclass
class VideoInfo:
    id: str
    slug: str | None
    title: str
    page_url: str
    thumb: str | None = None
    description: str | None = None
    categories: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    qualities: list[Quality] = field(default_factory=list)
    resolved_at: float = field(default_factory=time.time)

    def to_dict(self, base: str = "") -> dict[str, Any]:
        base = base.rstrip("/")
        out = {
            "id": self.id,
            "slug": self.slug,
            "title": self.title,
            "page_url": self.page_url,
            "thumbnail": self.thumb,
            "description": self.description,
            "categories": self.categories,
            "tags": self.tags,
            "resolved_at": int(self.resolved_at),
            "qualities": [],
        }
        for q in self.qualities:
            # the label becomes part of a stream ident, so it must be digits or "default"
            label = q.label if q.label.isdigit() else (str(q.height) if q.height else "default")
            ident = f"{self.id}-{label}.mp4" if label != "default" else f"{self.id}.mp4"
            out["qualities"].append(
                {
                    "label": label,
                    "height": q.height,
                    "stream_url": f"{base}/api/stream/{ident}",
                    "download_url": f"{base}/api/download/{ident}",
                    "direct": q.cdn_url,
                    "direct_expires_at": int(q.expires_at) if q.expires_at else None,
                }
            )
        return out

    def pick(self, quality: str | None) -> Quality:
        if not self.qualities:
            raise NotFound("no playable qualities for this video")
        if not quality:
            return self.best_quality()
        wanted = quality.lower().strip().removesuffix(".mp4")
        for q in self.qualities:
            if q.label.lower() == wanted:
                return q
        raise NotFound(f"quality '{quality}' not offered; available: {self.available()}")

    def best_quality(self) -> Quality:
        def rank(q: Quality) -> int:
            return q.height or 0

        return max(self.qualities, key=rank)

    def available(self) -> list[str]:
        return [q.label for q in self.qualities]


def _clean(value: str) -> str:
    return htmllib.unescape(value.replace("\\'", "'").replace('\\"', '"')).strip()


def parse_flashvars(page: str) -> dict[str, str]:
    block = _FLASHVARS.search(page)
    if not block:
        return {}
    return {k: _clean(v) for k, v in _PAIR.findall(block.group(1))}


def _normalise_target(target: str) -> str:
    """Accepts a full page URL, /video/<slug>/, a slug, or a bare numeric id."""
    target = target.strip()
    try:
        parsed = urllib.parse.urlsplit(target)
    except ValueError as exc:
        raise NotFound(f"cannot understand '{target}'") from exc
    if parsed.scheme or parsed.netloc:
        if not _is_site_url(target):
            raise NotFound(f"'{target}' is not a URL on the configured felixporn site")
        m = re.fullmatch(r"/video/([^/?#]+)/?", parsed.path)
        if not m:
            raise NotFound(f"'{target}' is not a felixporn video page URL")
        return f"/video/{m.group(1)}/"
    target = target.strip("/")
    if target.startswith("video/"):
        return f"/{target}/"
    if re.fullmatch(r"\d+", target):
        return f"/video/{target}/"
    if re.fullmatch(r"[A-Za-z0-9\-_]+", target):
        return f"/video/{target}/"
    raise NotFound(f"cannot understand '{target}'")


def _is_site_url(url: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(url)
        base = urllib.parse.urlsplit(settings.base_url)
        hostname = (parts.hostname or "").lower()
        base_hostname = (base.hostname or "").lower()
        if not hostname or not base_hostname or parts.scheme.lower() != base.scheme.lower():
            return False
        if parts.username is not None or parts.password is not None:
            return False
        base_root = base_hostname.removeprefix("www.")
        if hostname not in {base_root, f"www.{base_root}"}:
            return False
        expected_port = base.port or (443 if base.scheme.lower() == "https" else 80)
        actual_port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
        return actual_port == expected_port
    except ValueError:
        return False


def _describe(exc: BaseException) -> str:
    """Error text that is never empty, so a failure stays diagnosable."""
    text = str(exc).strip()
    return text or type(exc).__name__


class Resolver:
    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    async def client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            headers = {
                "User-Agent": settings.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": settings.base_url + "/",
            }
            kwargs: dict[str, Any] = {
                "headers": headers,
                "timeout": httpx.Timeout(settings.connect_timeout, read=settings.read_timeout),
                "follow_redirects": False,
                "limits": httpx.Limits(max_connections=64, max_keepalive_connections=32),
            }
            if settings.outbound_proxy:
                kwargs["proxy"] = settings.outbound_proxy
            self._client = httpx.AsyncClient(**kwargs)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    def reset_session(self) -> None:
        """Forget the upstream session cookie, keeping the shared client open.

        Closing the client here would kill other requests that are streaming
        through it right now.
        """
        if self._client is not None and not self._client.is_closed:
            self._client.cookies.clear()

    async def _get(self, url: str, *, headers: dict[str, str] | None = None, timeout: float | None = None) -> httpx.Response:
        client = await self.client()
        return await client.get(url, headers=headers, timeout=timeout or httpx.Timeout(settings.connect_timeout, read=settings.read_timeout))

    # page

    async def fetch_page(self, target: str) -> tuple[str, str]:
        client = await self.client()
        path = _normalise_target(target)
        url = settings.base_url + path
        for _ in range(5):
            r = await client.get(url)
            if r.status_code not in (301, 302, 303, 307, 308) or not r.headers.get("location"):
                break
            nxt = urllib.parse.urljoin(str(r.url), r.headers["location"])
            if not _is_site_url(nxt):
                raise UpstreamError("upstream redirected outside the configured site")
            # unknown ids/slugs are bounced to the front page instead of 404
            if path.startswith("/video/") and urllib.parse.urlparse(nxt).path.rstrip("/") == "":
                raise NotFound(f"no such video: {target}")
            url = nxt
        else:
            raise UpstreamError("upstream page exceeded the redirect limit")
        if r.status_code == 404:
            raise NotFound(f"no such video: {target}")
        if r.status_code >= 400:
            raise UpstreamError(f"page fetch failed: HTTP {r.status_code}")
        return str(r.url), r.text

    # qualities

    async def _exchange(self, signed_url: str) -> tuple[str, float | None]:
        """Trade the signed /get_stream URL for the CDN URL + expiry."""
        if not _is_site_url(signed_url):
            raise UpstreamError("upstream provided a token URL outside the configured site")
        client = await self.client()
        headers = {
            "Referer": settings.base_url + "/",
            "Accept": "*/*",
            "Range": "bytes=0-1023",
        }
        r = await client.get(signed_url, headers=headers)
        loc = r.headers.get("location")
        if r.status_code in (301, 302, 303, 307, 308) and loc:
            cdn = str(httpx.URL(loc))
            expires = None
            m = re.search(r"[?&]expires=(\d+)", cdn)
            if m:
                raw = int(m.group(1))
                expires = raw / 1000.0 if raw > 10_000_000_000 else float(raw)
            return cdn, expires
        body = r.text[:80] if r.headers.get("content-type", "").startswith("text") else ""
        raise UpstreamError(f"token rejected by upstream (HTTP {r.status_code} {body.strip()!r})")

    async def _ok_ru_qualities(self, blob: str, key: str, ids: str, video_id: str) -> list[Quality]:
        """Path A: decrypt the payload, ask ok.ru for the real MP4 links."""
        client = await self.client()
        token = kvs_decrypt(blob, key)
        url = _OK_API + urllib.parse.quote(token, safe="-._~") + "&vids=" + urllib.parse.quote(ids, safe=",")
        r = await client.get(url, headers={"Accept": "application/json", "Referer": settings.base_url + "/"})
        if r.status_code >= 400:
            raise UpstreamError(f"ok.ru lookup failed: HTTP {r.status_code}")
        try:
            payload = r.json() or {}
        except ValueError as exc:
            raise UpstreamError(f"ok.ru answer is not JSON: {r.text[:80]!r}") from exc
        if not isinstance(payload, dict):
            raise UpstreamError("ok.ru answer is not a JSON object")
        if payload.get("error_code"):
            # e.g. IP_BLOCKED: this exit IP may not call video.get
            raise UpstreamError(f"ok.ru refused the lookup: {payload.get('error_msg') or payload['error_code']}")
        videos = payload.get("videos") or []
        if not videos:
            raise UpstreamError(f"ok.ru has no stream for video {video_id}")
        out: list[Quality] = []
        seen: set[str] = set()
        for field_name, label, height in _OK_QUALITIES:
            for video in videos:
                if not isinstance(video, dict):
                    continue
                link = video.get(field_name)
                if not link or not str(link).startswith("http") or label in seen:
                    continue
                expires = None
                m = re.search(r"[?&]expires=(\d+)", str(link))
                if m:
                    raw = int(m.group(1))
                    expires = raw / 1000.0 if raw > 10_000_000_000 else float(raw)
                seen.add(label)
                out.append(Quality(label=label, height=height, signed_url=str(link), cdn_url=str(link), expires_at=expires))
        if not out:
            raise UpstreamError("ok.ru answer carried no usable MP4 link")
        out.sort(key=lambda q: q.height or 0)
        return out

    async def resolve(self, target: str) -> VideoInfo:
        """Full resolve with one automatic retry (signed tokens go stale)."""
        last: Exception | None = None
        for attempt in (1, 2):
            try:
                return await self._resolve_once(target)
            except NotFound:
                raise
            except httpx.ProxyError as exc:
                # a 407/bad proxy will never fix itself with a retry
                raise UpstreamError(
                    f"FELIX_PROXY refused the request ({exc}). Check the proxy URL, "
                    "the credentials and that the proxy service is still active."
                ) from exc
            except Exception as exc:  # UpstreamError, httpx errors, parse failures
                last = exc
                self.reset_session()  # fresh cookie, without closing live streams
                if attempt == 1:
                    await asyncio.sleep(0.6)
        raise UpstreamError(f"resolve failed after retry: {_describe(last)}")

    async def _resolve_once(self, target: str) -> VideoInfo:
        page_url, page = await self.fetch_page(target)
        fv = parse_flashvars(page)
        vid = fv.get("video_id") or ""
        if not vid:
            m = re.search(r"/video/([^/\"']+)/", page_url)
            vid = ""
            slug_guess = m.group(1) if m else None
        else:
            slug_guess = None

        canonical = _CANONICAL.search(page)
        slug = None
        if canonical:
            m = re.search(r"/video/([^/?#]+)/", canonical.group(1))
            slug = m.group(1) if m else None
        slug = slug or slug_guess

        og = {k.lower(): htmllib.unescape(v) for k, v in _OG.findall(page)}
        title = fv.get("video_title") or og.get("title") or (slug or vid)
        thumb = fv.get("preview_url") or og.get("image")
        if thumb and thumb.startswith("/"):
            thumb = settings.base_url + thumb

        kvs_error: Exception | None = None
        qualities: list[Quality] = []
        gen = _GEN_MP4.search(page)
        if gen and not vid:
            # no flashvars on the page: the payload still carries the video id
            vid = gen.group(4)
        if gen:
            try:
                qualities = await self._ok_ru_qualities(*gen.groups())
            except Exception as exc:  # fall through to the plaintext path
                kvs_error = exc

        if not qualities:
            try:
                qualities = await self._signed_qualities(fv)
            except Exception as exc:
                if kvs_error:
                    raise UpstreamError(
                        f"no playable link: encrypted path failed ({_describe(kvs_error)}); "
                        f"plaintext path failed ({_describe(exc)})"
                    ) from exc
                raise

        cats = [c.strip() for c in (fv.get("video_categories") or "").split(",") if c.strip()]
        tags = [t.strip() for t in (fv.get("video_tags") or "").split(",") if t.strip()]
        return VideoInfo(
            id=vid,
            slug=slug,
            title=title,
            page_url=page_url,
            thumb=thumb,
            description=og.get("description"),
            categories=cats,
            tags=tags,
            qualities=qualities,
        )

    async def _signed_qualities(self, fv: dict[str, str]) -> list[Quality]:
        """Path B: trade the plaintext /get_stream token for a CDN url."""
        qualities: list[Quality] = []
        for url_key, text_key in QUALITY_FIELDS:
            signed = fv.get(url_key)
            if not signed or not signed.startswith("http"):
                continue
            label = (fv.get(text_key) or "").strip() or "default"
            height = None
            m = re.match(r"(\d{3,4})", label)
            if m:
                height = int(m.group(1))
            else:
                m2 = re.search(r"-(\d{3,4})\.mp4", signed)
                if m2:
                    height = int(m2.group(1))
            # the label ends up in /api/stream/<id>-<label>.mp4, so keep digits only
            if height is not None:
                label = str(height)
            qualities.append(Quality(label=label, height=height, signed_url=signed))

        if not qualities:
            raise NotFound("no plaintext stream token on the page")

        results = await asyncio.gather(
            *(self._exchange(q.signed_url) for q in qualities), return_exceptions=True
        )
        ok: list[Quality] = []
        errors: list[str] = []
        for q, res in zip(qualities, results):
            if isinstance(res, Exception):
                errors.append(f"{q.label}: {res}")
                continue
            cdn, expires = res
            q.cdn_url, q.expires_at = cdn, expires
            ok.append(q)
        if not ok:
            raise UpstreamError("all qualities rejected: " + "; ".join(errors))

        ok.sort(key=lambda q: q.height or 0)
        return ok

    # browse

    async def browse(self, page: int = 1, query: str | None = None) -> dict[str, Any]:
        client = await self.client()
        if query:
            q = re.sub(r"[^A-Za-z0-9\-_ ]", "", query).strip().replace(" ", "-").lower()
            if not q:
                raise NotFound("empty search query")
            url = f"{settings.base_url}/search/{q}/" + (f"{page}/" if page > 1 else "")
        else:
            url = f"{settings.base_url}/videos/" + (f"{page}/" if page > 1 else "")
        r = await client.get(url)
        if r.status_code == 404:
            return {"page": page, "query": query, "count": 0, "items": []}
        if r.status_code >= 400:
            raise UpstreamError(f"listing fetch failed: HTTP {r.status_code}")
        items = parse_listing(r.text)
        return {"page": page, "query": query, "count": len(items), "items": items}


def parse_listing(page: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in _CARD_TAG.finditer(page):
        tag = m.group(0)
        attrs = {k.lower(): (v1 or v2) for k, v1, v2 in _ATTR.findall(tag)}
        href = attrs.get("href") or ""
        hm = re.search(r"/video/([^/?#]+)/", href)
        if not hm:
            continue
        slug = hm.group(1)
        if slug in seen:
            continue
        seen.add(slug)
        next_card = _CARD_TAG.search(page, m.end())
        window = page[m.end(): next_card.start() if next_card else m.end() + 2500]
        card_attrs = [(k.lower(), v1 or v2) for k, v1, v2 in _ATTR.findall(tag + window)]
        thumb = None
        tm = re.search(r'data-original="([^"]+)"', window) or re.search(r'<img[^>]+src="(/images/thumb/[^"]+)"', window)
        if tm:
            thumb = tm.group(1)
            if thumb.startswith("/"):
                thumb = settings.base_url + thumb
        hd = None
        hm2 = re.search(r'<span class="hd-icon[^"]*">([^<]{1,6})</span>', window)
        if hm2:
            hd = hm2.group(1).strip()
        categories = _listing_values(card_attrs, ("data-category", "data-categories"))
        tags = _listing_values(card_attrs, ("data-tag", "data-tags"))
        duration_value = next(
            (value for key, value in card_attrs if key in ("data-duration", "duration", "data-length")),
            None,
        )
        if duration_value is None:
            duration_match = re.search(
                r'<[^>]+class=["\'][^"\']*\bduration\b[^"\']*["\'][^>]*>([^<]+)',
                window,
                re.I,
            )
            duration_value = duration_match.group(1).strip() if duration_match else None
        uploaded_value = next(
            (
                value for key, value in card_attrs
                if key in ("data-date", "data-uploaded", "data-upload-date", "datetime", "data-created-at")
            ),
            None,
        )
        uploaded_at = _listing_date(uploaded_value)
        items.append(
            {
                "slug": slug,
                "title": htmllib.unescape(attrs.get("title") or slug.replace("-", " ").title()),
                "page_url": f"{settings.base_url}/video/{urllib.parse.quote(slug, safe='-_')}/",
                "thumbnail": thumb,
                "badge": hd,
                "categories": categories,
                "tags": tags,
                "duration_seconds": _listing_duration(duration_value),
                "uploaded_at": uploaded_at,
            }
        )
    return items


def _listing_values(attributes: list[tuple[str, str]], names: tuple[str, ...]) -> list[str]:
    values: list[str] = []
    for key, raw in attributes:
        if key not in names:
            continue
        values.extend(
            value.strip()
            for value in re.split(r"[,|]", htmllib.unescape(raw))
            if value.strip() and value.strip() not in values
        )
    return values


def _listing_duration(raw: str | None) -> int | None:
    if not raw:
        return None
    value = raw.strip()
    if value.isdigit():
        return int(value)
    if not re.fullmatch(r"\d{1,3}(?::\d{1,2}){1,2}", value):
        return None
    parts = [int(part) for part in value.split(":")]
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds


def _listing_date(raw: str | None) -> str | None:
    if not raw:
        return None
    match = re.match(r"(\d{4}-\d{2}-\d{2})", raw.strip())
    if not match:
        return None
    try:
        return time.strftime("%Y-%m-%d", time.strptime(match.group(1), "%Y-%m-%d"))
    except ValueError:
        return None
