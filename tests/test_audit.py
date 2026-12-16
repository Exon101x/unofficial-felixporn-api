from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from felixdl import storage

from felixdl import cli, main, ui
from felixdl.async_client import async_batch_download
from felixdl.config import _bool, _positive_int
from felixdl.cache import TTLCache
from felixdl.resolver import (
    NotFound,
    Quality,
    Resolver,
    UpstreamError,
    VideoInfo,
    _normalise_target,
    kvs_decrypt,
    parse_listing,
)
from felixdl.security import _hits, _rate_limited
from felixdl.tui import Menu


class ConfigurationTests(unittest.TestCase):
    def test_query_key_boolean_is_case_and_whitespace_insensitive(self) -> None:
        for value in ("FALSE", " False ", "NO", "off", "0"):
            with self.subTest(value=value), patch.dict("os.environ", {"FELIX_ALLOW_QUERY_KEY": value}):
                self.assertFalse(_bool("FELIX_ALLOW_QUERY_KEY", True))

        with patch.dict("os.environ", {"FELIX_ALLOW_QUERY_KEY": " yes "}):
            self.assertTrue(_bool("FELIX_ALLOW_QUERY_KEY", False))

    def test_stream_and_batch_limits_must_be_positive(self) -> None:
        for name in ("FELIX_MAX_STREAMS", "FELIX_MAX_BATCH"):
            with self.subTest(name=name), patch.dict("os.environ", {name: "0"}):
                with self.assertRaisesRegex(ValueError, "must be at least 1"):
                    _positive_int(name, 10)

    def test_cache_size_must_not_be_negative(self) -> None:
        from felixdl.cache import TTLCache

        with self.assertRaisesRegex(ValueError, "max_entries must be zero"):
            TTLCache(-1)


class RateLimitWindowTests(unittest.TestCase):
    def test_request_at_exact_window_boundary_is_not_limited(self) -> None:
        _hits.clear()
        with (
            patch("felixdl.security.settings.api_keys", ["window-test-key"]),
            patch("felixdl.security.settings.rate_limit_per_min", 1),
            patch("felixdl.security.time.time", side_effect=[100, 160]),
        ):
            self.assertFalse(_rate_limited("window-test-key"))
            self.assertFalse(_rate_limited("window-test-key"))


class PlaylistOwnerIsolationTests(unittest.TestCase):
    def test_add_remove_and_read_require_playlist_owner(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch("felixdl.storage.settings.database_path", str(Path(directory) / "owner.sqlite3")):
                first = storage.create_playlist("owner-a", "Private")
                item = {
                    "id": "123",
                    "slug": "example",
                    "title": "Example",
                    "page_url": "https://example.test/video/example/",
                    "thumbnail": None,
                }
                self.assertFalse(storage.add_playlist_item("owner-b", first["id"], item))
                self.assertFalse(storage.remove_playlist_item("owner-b", first["id"], "123"))
                self.assertIsNone(storage.playlist("owner-b", first["id"]))
                self.assertTrue(storage.add_playlist_item("owner-a", first["id"], item))
                self.assertTrue(storage.remove_playlist_item("owner-a", first["id"], "123"))


class CacheExpiryReportingTests(unittest.IsolatedAsyncioTestCase):
    async def test_size_prunes_expired_entries(self) -> None:
        cache = TTLCache()
        with patch("felixdl.cache.time.time", side_effect=[100.0, 102.0]):
            await cache.set("expired", "value", 1)
            self.assertEqual(await cache.size(), 0)

    def test_negative_capacity_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "zero or a positive"):
            TTLCache(-1)


class RateLimitWindowTests(unittest.TestCase):
    def test_hit_expires_at_exactly_sixty_seconds(self) -> None:
        _hits.clear()
        with (
            patch("felixdl.security.settings.api_keys", ["rate-window-key"]),
            patch("felixdl.security.settings.rate_limit_per_min", 1),
            patch("felixdl.security.time.time", side_effect=[100.0, 160.0]),
        ):
            self.assertFalse(_rate_limited("rate-window-key"))
            self.assertFalse(_rate_limited("rate-window-key"))
        _hits.clear()


class BatchLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_batch_over_limit_is_rejected_without_dropping_targets(self) -> None:
        transport = httpx.ASGITransport(app=main.app)
        with (
            patch.object(main.settings, "api_keys", ["audit-batch-key"]),
            patch.object(main.settings, "max_batch", 1),
            patch.object(main, "get_info", new=AsyncMock()) as resolve,
        ):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/api/resolve/batch",
                    headers={"X-API-Key": "audit-batch-key"},
                    json={"urls": ["first", "second"]},
                )

        self.assertEqual(response.status_code, 413)
        resolve.assert_not_awaited()

    async def test_batch_rejects_non_string_targets(self) -> None:
        transport = httpx.ASGITransport(app=main.app)
        with (
            patch.object(main.settings, "api_keys", ["audit-batch-shape-key"]),
            patch.object(main, "get_info", new=AsyncMock()) as resolve,
        ):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/api/resolve/batch",
                    headers={"X-API-Key": "audit-batch-shape-key"},
                    json={"urls": ["valid", None]},
                )

        self.assertEqual(response.status_code, 400)
        resolve.assert_not_awaited()


class StreamCleanupTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _upstream() -> SimpleNamespace:
        async def chunks(_size: int):
            yield b"video"

        return SimpleNamespace(
            status_code=200,
            headers={"content-type": "video/mp4"},
            aiter_bytes=chunks,
            aclose=AsyncMock(side_effect=RuntimeError("close failed")),
        )

    @staticmethod
    def _info() -> VideoInfo:
        return VideoInfo(
            id="12",
            slug="cleanup-test",
            title="cleanup test",
            page_url="https://www.felixporn.com/video/cleanup-test/",
            qualities=[Quality(label="720", height=720, signed_url="x", cdn_url="https://cdn.test/v")],
        )

    async def test_head_close_failure_releases_stream_slot(self) -> None:
        semaphore = asyncio.Semaphore(1)
        with (
            patch.object(main, "_stream_sem", semaphore),
            patch.object(main, "_open_upstream", new=AsyncMock(return_value=(self._upstream(), self._info()))),
            self.assertRaisesRegex(RuntimeError, "close failed"),
        ):
            await main._pipe("12-720", SimpleNamespace(method="HEAD", headers={}), None, False)

        await asyncio.wait_for(semaphore.acquire(), timeout=1)
        semaphore.release()

    async def test_body_close_failure_releases_stream_slot(self) -> None:
        semaphore = asyncio.Semaphore(1)
        with (
            patch.object(main, "_stream_sem", semaphore),
            patch.object(main, "_open_upstream", new=AsyncMock(return_value=(self._upstream(), self._info()))),
        ):
            response = await main._pipe("12-720", SimpleNamespace(method="GET", headers={}), None, False)
            with self.assertRaisesRegex(RuntimeError, "close failed"):
                async for _ in response.body_iterator:
                    pass

        await asyncio.wait_for(semaphore.acquire(), timeout=1)
        semaphore.release()


class ResolverInputTests(unittest.IsolatedAsyncioTestCase):
    def test_full_url_must_belong_to_configured_site(self) -> None:
        with patch("felixdl.resolver.settings.base_url", "https://www.felixporn.com"):
            self.assertEqual(
                _normalise_target("https://felixporn.com/video/example/"),
                "/video/example/",
            )
            with self.assertRaises(NotFound):
                _normalise_target("https://evil.example/video/example/")
            with self.assertRaises(NotFound):
                _normalise_target("https://[")

    def test_listing_links_are_canonicalized_to_configured_site(self) -> None:
        with patch("felixdl.resolver.settings.base_url", "https://www.felixporn.com"):
            item = parse_listing(
                '<a class="thumb" href="https://evil.example/video/example/" title="Example"></a>'
            )[0]
        self.assertEqual(item["page_url"], "https://www.felixporn.com/video/example/")

    async def test_page_redirect_to_another_host_is_rejected(self) -> None:
        response = httpx.Response(
            302,
            headers={"location": "http://127.0.0.1/admin"},
            request=httpx.Request("GET", "https://www.felixporn.com/video/example/"),
        )
        client = SimpleNamespace(get=AsyncMock(return_value=response))
        resolver = Resolver()
        with (
            patch("felixdl.resolver.settings.base_url", "https://www.felixporn.com"),
            patch.object(resolver, "client", new=AsyncMock(return_value=client)),
            self.assertRaisesRegex(UpstreamError, "outside the configured site"),
        ):
            await resolver.fetch_page("example")
        client.get.assert_awaited_once()

    def test_kdf_iteration_count_is_bounded_before_derivation(self) -> None:
        payload = base64.b64encode(
            json.dumps(
                {
                    "salt": "00",
                    "iv": "00" * 16,
                    "ciphertext": "",
                    "iterations": 100_001,
                }
            ).encode()
        ).decode()
        with self.assertRaisesRegex(UpstreamError, "iterations must be between"):
            kvs_decrypt(payload, "key")

    def test_malformed_encrypted_payload_is_rejected_cleanly(self) -> None:
        with self.assertRaisesRegex(UpstreamError, "cannot read encrypted player payload"):
            kvs_decrypt("not-valid-base64!", "key")

    def test_kdf_rejects_invalid_iv_before_derivation(self) -> None:
        payload = base64.b64encode(
            json.dumps(
                {
                    "salt": "00",
                    "iv": "00",
                    "ciphertext": "00" * 16,
                }
            ).encode()
        ).decode()
        with self.assertRaisesRegex(UpstreamError, "iv must be exactly 16 bytes"):
            kvs_decrypt(payload, "key")


class CliEdgeCaseTests(unittest.TestCase):
    def test_empty_menu_returns_none(self) -> None:
        self.assertIsNone(Menu([], []).run())

    def test_unknown_length_progress_reports_received_bytes(self) -> None:
        output = io.StringIO()
        with patch.object(ui, "_is_tty", return_value=False), contextlib.redirect_stdout(output):
            with ui.progress(label="download") as progress:
                progress.update(100)
                progress.update(200)
        self.assertIn("100 B", output.getvalue())
        self.assertIn("300 B", output.getvalue())

    def test_search_forwards_limit_to_api(self) -> None:
        requests: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                json={"items": [], "page": 1, "count": 0},
                request=request,
            )

        api_client = httpx.Client(
            base_url="http://api.test",
            transport=httpx.MockTransport(respond),
        )
        with patch.object(cli, "client", return_value=api_client), contextlib.redirect_stderr(io.StringIO()):
            cli.cmd_search(SimpleNamespace(query=None, page=1, limit=50))

        self.assertEqual(requests[0].url.params["limit"], "50")


class AsyncDownloadCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancellation_removes_partial_file(self) -> None:
        started = asyncio.Event()
        release = asyncio.Event()

        class Download:
            headers = {}

            def raise_for_status(self) -> None:
                return None

            async def aiter_bytes(self, _chunk_size: int):
                yield b"partial"
                started.set()
                await release.wait()

        class Resolve:
            def raise_for_status(self) -> None:
                return None

            def json(self):
                return {
                    "id": "123",
                    "slug": "example",
                    "qualities": [
                        {"label": "720", "download_url": "https://api.test/api/download/123-720.mp4"}
                    ],
                }

        class Stream:
            async def __aenter__(self):
                return Download()

            async def __aexit__(self, *_args) -> None:
                return None

        class Client:
            def __init__(self, **_kwargs) -> None:
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args) -> None:
                return None

            async def get(self, _path: str, **_kwargs):
                return Resolve()

            def stream(self, _method: str, _path: str):
                return Stream()

        with tempfile.TemporaryDirectory() as directory:
            with patch("felixdl.async_client.httpx.AsyncClient", Client):
                task = asyncio.create_task(
                    async_batch_download(
                        ["example"],
                        api_url="https://api.test",
                        api_key="key",
                        output_dir=directory,
                    )
                )
                await asyncio.wait_for(started.wait(), timeout=1)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

            self.assertEqual(list(Path(directory).glob("*.part")), [])
