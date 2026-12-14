from __future__ import annotations

import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from felixdl import main
from felixdl.resolver import Quality, VideoInfo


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
        with (
            patch.object(main, "_stream_sem", semaphore),
            patch.object(main, "_open_upstream", new=AsyncMock(return_value=(self._upstream(), self._info()))),
        ):
            response = await main._pipe("424242-720", request, None, False)
            # the client went away before the body was iterated
            await response.background()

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


if __name__ == "__main__":
    unittest.main()
