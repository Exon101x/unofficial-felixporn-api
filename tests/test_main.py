from __future__ import annotations

import asyncio
import httpx
import time
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from felixdl import cli, main
from felixdl.cache import TTLCache
from felixdl.resolver import Quality, Resolver, VideoInfo


class CacheSizeTests(unittest.IsolatedAsyncioTestCase):
    async def test_size_excludes_and_prunes_expired_entries(self) -> None:
        cache = TTLCache()
        with patch("felixdl.cache.time.time", return_value=100):
            await cache.set("expired", "value", ttl=1)
        with patch("felixdl.cache.time.time", return_value=102):
            self.assertEqual(await cache.size(), 0)
            self.assertEqual(cache._data, {})


class CacheExpiryTests(unittest.IsolatedAsyncioTestCase):
    def test_expired_zero_timestamp_is_not_treated_as_missing(self) -> None:
        info = VideoInfo(
            id="1",
            slug=None,
            title="test",
            page_url="https://example.test/video/1/",
            qualities=[
                Quality(
                    label="720",
                    height=720,
                    signed_url="https://cdn.example.test/video",
                    expires_at=0,
                )
            ],
        )
        self.assertIsNone(main._cache_ttl(info))

    def test_app_version_matches_package_version(self) -> None:
        from felixdl import __version__

        self.assertEqual(main.app.version, __version__)

    async def test_links_near_expiry_are_not_cached(self) -> None:
        now = time.time()
        info = VideoInfo(
            id="987654321",
            slug="cache-expiry-regression",
            title="test",
            page_url="https://example.test/video/cache-expiry-regression/",
            qualities=[
                Quality(
                    label="720",
                    height=720,
                    signed_url="https://cdn.example.test/video",
                    cdn_url="https://cdn.example.test/video",
                    expires_at=now + 300,
                )
            ],
        )
        cache_keys = (
            "v:/video/987654321/",
            "id:987654321",
            "v:/video/cache-expiry-regression/",
        )
        for key in cache_keys:
            await main.cache.set(key, info, 3600)

        with patch.object(main.resolver, "resolve", new=AsyncMock(return_value=info)):
            resolved = await main.get_info("987654321", force=True)

        self.assertIs(resolved, info)
        for key in cache_keys:
            self.assertIsNone(await main.cache.get(key), key)


class StreamCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancellation_during_open_releases_stream_slot(self) -> None:
        semaphore = asyncio.Semaphore(1)
        entered_open = asyncio.Event()

        async def blocked_open(*args, **kwargs):
            entered_open.set()
            await asyncio.Event().wait()

        request = SimpleNamespace(method="GET", headers={})
        with (
            patch.object(main, "_stream_sem", semaphore),
            patch.object(main, "_open_upstream", side_effect=blocked_open),
        ):
            task = asyncio.create_task(main._pipe("123", request, None, False))
            await asyncio.wait_for(entered_open.wait(), timeout=1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            await asyncio.wait_for(semaphore.acquire(), timeout=1)
            semaphore.release()


class StreamSlotReleaseTests(unittest.IsolatedAsyncioTestCase):
    def _upstream(self) -> SimpleNamespace:
        async def chunks(_size: int):
            yield b"\x00\x00\x00\x18ftyp"

        return SimpleNamespace(
            status_code=206,
            headers={"content-type": "video/mp4", "content-length": "12"},
            aiter_bytes=chunks,
            aclose=AsyncMock(),
        )

    def _info(self) -> VideoInfo:
        return VideoInfo(
            id="424242",
            slug="slot-test",
            title="slot test",
            page_url="https://example.test/video/slot-test/",
            qualities=[Quality(label="720", height=720, signed_url="x", cdn_url="https://cdn.test/v")],
        )

    async def test_slot_is_released_when_body_never_starts(self) -> None:
        semaphore = asyncio.Semaphore(1)
        request = SimpleNamespace(method="GET", headers={})
        upstream = self._upstream()
        with (
            patch.object(main, "_stream_sem", semaphore),
            patch.object(main, "_open_upstream", new=AsyncMock(return_value=(upstream, self._info()))),
        ):
            response = await main._pipe("424242-720", request, None, False)
            # the client went away before the body was iterated
            await response.background()

        upstream.aclose.assert_awaited_once()
        await asyncio.wait_for(semaphore.acquire(), timeout=1)
        semaphore.release()

    async def test_slot_is_released_after_a_full_body(self) -> None:
        semaphore = asyncio.Semaphore(1)
        request = SimpleNamespace(method="GET", headers={})
        with (
            patch.object(main, "_stream_sem", semaphore),
            patch.object(main, "_open_upstream", new=AsyncMock(return_value=(self._upstream(), self._info()))),
        ):
            response = await main._pipe("424242-720", request, None, False)
            async for _ in response.body_iterator:
                pass
            await response.background()

        await asyncio.wait_for(semaphore.acquire(), timeout=1)
        semaphore.release()


class SingleFlightTests(unittest.IsolatedAsyncioTestCase):
    async def test_parallel_callers_share_one_resolve(self) -> None:
        info = VideoInfo(
            id="777001",
            slug="single-flight",
            title="single flight",
            page_url="https://example.test/video/single-flight/",
            qualities=[Quality(label="720", height=720, signed_url="x", cdn_url="https://cdn.test/v")],
        )
        calls = 0

        async def slow_resolve(_target: str) -> VideoInfo:
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return info

        with patch.object(main.resolver, "resolve", side_effect=slow_resolve):
            first, second = await asyncio.gather(main.get_info("777001"), main.get_info("777001"))

        self.assertIs(first, info)
        self.assertIs(second, info)
        self.assertEqual(calls, 1)


class QualityLabelTests(unittest.TestCase):
    def test_text_label_becomes_a_valid_stream_ident(self) -> None:
        info = VideoInfo(
            id="5947",
            slug="label-test",
            title="label test",
            page_url="https://example.test/video/label-test/",
            qualities=[Quality(label="720p", height=720, signed_url="x")],
        )
        data = info.to_dict("http://api.test")
        self.assertEqual(data["qualities"][0]["label"], "720")
        self.assertTrue(data["qualities"][0]["stream_url"].endswith("/api/stream/5947-720.mp4"))


class UpstreamRangeTests(unittest.IsolatedAsyncioTestCase):
    async def test_unsatisfiable_range_is_forwarded_without_retry(self) -> None:
        info = VideoInfo(
            id="424242",
            slug="range-test",
            title="range test",
            page_url="https://example.test/video/range-test/",
            qualities=[Quality(label="720", height=720, signed_url="x", cdn_url="https://cdn.test/v")],
        )
        request = httpx.Request("GET", "https://cdn.test/v")
        response = httpx.Response(416, headers={"content-range": "bytes */12"}, request=request)
        client = SimpleNamespace(
            build_request=lambda method, url, headers: httpx.Request(method, url, headers=headers),
            send=AsyncMock(return_value=response),
        )
        with (
            patch.object(main, "get_info", new=AsyncMock(return_value=info)),
            patch.object(main.resolver, "client", new=AsyncMock(return_value=client)),
        ):
            upstream, _ = await main._open_upstream("424242", "720", "bytes=99-", False)

        self.assertEqual(upstream.status_code, 416)
        self.assertEqual(upstream.headers["content-range"], "bytes */12")
        client.send.assert_awaited_once()


class BrowseResponseTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_listing_has_zero_count(self) -> None:
        resolver = Resolver()
        request = httpx.Request("GET", "https://example.test/videos/")
        client = SimpleNamespace(get=AsyncMock(return_value=httpx.Response(404, request=request)))
        with patch.object(resolver, "client", new=AsyncMock(return_value=client)):
            result = await resolver.browse()

        self.assertEqual(result, {"page": 1, "query": None, "count": 0, "items": []})


class DownloadLimitTests(unittest.TestCase):
    def test_limit_is_an_exact_byte_cap(self) -> None:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"x" * 100, request=request)
        )
        api_client = httpx.Client(base_url="http://api.test", transport=transport)
        info = {"qualities": [{"label": "720", "download_url": "/api/download/1-720.mp4"}]}

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "video.mp4"
            with (
                patch.object(cli, "client", return_value=api_client),
                patch.object(cli.ui, "warn"),
            ):
                size, _ = cli.save_video(info, "720", str(output), limit=17)

            self.assertEqual(size, 17)
            self.assertEqual(output.stat().st_size, 17)
        api_client.close()

    def test_negative_limit_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "positive byte count"):
            cli.save_video({"qualities": []}, "720", "unused.mp4", limit=-1)


class BrowserUITests(unittest.IsolatedAsyncioTestCase):
    async def test_ui_sign_in_sets_http_only_cookie_for_api_access(self) -> None:
        info = VideoInfo(
            id="5947",
            slug="browser-test",
            title="browser test",
            page_url="https://example.test/video/browser-test/",
            qualities=[Quality(label="720", height=720, signed_url="x")],
        )
        transport = httpx.ASGITransport(app=main.app)
        with (
            patch.object(main.settings, "api_keys", ["browser-ui-test-key"]),
            patch.object(main, "get_info", new=AsyncMock(return_value=info)),
        ):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                page = await client.get("/ui")
                self.assertEqual(page.status_code, 200)
                self.assertIn("Resolve video", page.text)
                self.assertIn("Your media workspace", page.text)
                self.assertIn("Private by design", page.text)
                self.assertIn('id="browseForm"', page.text)
                self.assertEqual(
                    (await client.post("/ui/session", json={"api_key": "wrong"})).status_code,
                    401,
                )
                signed_in = await client.post(
                    "/ui/session",
                    json={"api_key": "browser-ui-test-key"},
                )
                self.assertEqual(signed_in.status_code, 200)
                self.assertIn("httponly", signed_in.headers["set-cookie"].lower())

                current_session = await client.get("/ui/session")
                self.assertEqual(current_session.status_code, 200)
                resolved = await client.get("/api/resolve", params={"url": "browser-test"})
                self.assertEqual(resolved.status_code, 200)
                self.assertTrue(resolved.json()["ok"])

                signed_out = await client.delete("/ui/session")
                self.assertEqual(signed_out.status_code, 204)
                rejected = await client.get("/ui/session")
                self.assertEqual(rejected.status_code, 401)


if __name__ == "__main__":
    unittest.main()
