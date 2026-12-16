from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from felixdl import main
from felixdl.async_client import async_batch_download
from felixdl.resolver import Quality, VideoInfo, parse_listing
from felixdl.security import _hits


class FakeDownloadResponse:
    headers = {"content-length": "5"}

    def raise_for_status(self) -> None:
        return None

    async def aiter_bytes(self, _chunk_size: int):
        yield b"hello"


class FakeAsyncClient:
    def __init__(self, **_kwargs) -> None:
        self.download = FakeDownloadResponse()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args) -> None:
        return None

    async def get(self, _path: str, params: dict[str, str]):
        return FakeResolveResponse(params["url"])

    def stream(self, _method: str, _path: str):
        return FakeStreamContext(self.download)


class FakeResolveResponse:
    def __init__(self, _target: str) -> None:
        self.info = {
            "id": "123",
            "slug": "example",
            "qualities": [
                {"label": "720", "download_url": "https://api.test/api/download/123-720.mp4"}
            ],
        }

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self.info


class FakeStreamContext:
    def __init__(self, response: FakeDownloadResponse) -> None:
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *_args) -> None:
        return None


class AddedFeaturesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.patchers = [
            patch.object(main.settings, "database_path", str(Path(self.temp.name) / "features.sqlite3")),
            patch.object(main.settings, "api_keys", ["user-key-one", "user-key-two"]),
            patch.object(main.settings, "admin_key", "test-admin-key"),
            patch.object(main.settings, "rate_limit_per_min", 120),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        _hits.clear()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://test",
        )

    async def asyncTearDown(self) -> None:
        await self.client.aclose()

    async def test_admin_can_create_and_revoke_per_key_limited_key(self) -> None:
        created = await self.client.post(
            "/api/admin/keys",
            headers={"X-Admin-Key": "test-admin-key"},
            json={"name": "integration key", "rate_limit": 1},
        )
        self.assertEqual(created.status_code, 201)
        secret = created.json()["key"]
        self.assertNotIn("key", (await self.client.get(
            "/api/admin/keys",
            headers={"X-Admin-Key": "test-admin-key"},
        )).json()["keys"][0])

        headers = {"X-API-Key": secret}
        self.assertEqual((await self.client.get("/api/playlists", headers=headers)).status_code, 200)
        self.assertEqual((await self.client.get("/api/playlists", headers=headers)).status_code, 429)

        revoked = await self.client.delete(
            "/api/admin/keys/integration%20key",
            headers={"X-Admin-Key": "test-admin-key"},
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual((await self.client.get("/api/playlists", headers=headers)).status_code, 401)

    async def test_metrics_require_admin_and_aggregate_routes_without_keys(self) -> None:
        rejected = await self.client.get("/api/metrics")
        self.assertEqual(rejected.status_code, 401)
        await self.client.get("/api/playlists", headers={"X-API-Key": "user-key-one"})
        response = await self.client.get(
            "/api/metrics",
            headers={"X-Admin-Key": "test-admin-key"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("/api/playlists", response.json()["routes"])
        self.assertNotIn("user-key-one", response.text)

    async def test_playlists_are_isolated_by_api_key(self) -> None:
        created = await self.client.post(
            "/api/playlists",
            headers={"X-API-Key": "user-key-one"},
            json={"name": "Watch later"},
        )
        self.assertEqual(created.status_code, 201)
        own = await self.client.get("/api/playlists", headers={"X-API-Key": "user-key-one"})
        other = await self.client.get("/api/playlists", headers={"X-API-Key": "user-key-two"})
        self.assertEqual(len(own.json()["playlists"]), 1)
        self.assertEqual(other.json()["playlists"], [])

    async def test_favorites_name_is_reserved_case_insensitively(self) -> None:
        response = await self.client.post(
            "/api/playlists",
            headers={"X-API-Key": "user-key-one"},
            json={"name": "fAvOrItEs"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("reserved", response.json()["detail"])

    async def test_host_header_is_not_used_for_generated_absolute_links(self) -> None:
        info = VideoInfo(
            id="4456",
            slug="host-header-test",
            title="Host header test",
            page_url="https://www.felixporn.com/video/host-header-test/",
            qualities=[Quality(label="720", height=720, signed_url="x")],
        )
        with (
            patch.object(main.settings, "public_base_url", ""),
            patch.object(main, "get_info", new=AsyncMock(return_value=info)),
        ):
            response = await self.client.get(
                "/api/resolve",
                params={"url": "host-header-test"},
                headers={"X-API-Key": "user-key-one", "Host": "attacker.example"},
            )

        self.assertEqual(response.status_code, 200)
        stream_url = response.json()["qualities"][0]["stream_url"]
        self.assertTrue(stream_url.startswith("/api/stream/"))
        self.assertNotIn("attacker.example", stream_url)

    async def test_favorites_and_playlist_items_persist_for_owner(self) -> None:
        info = VideoInfo(
            id="4455",
            slug="saved-video",
            title="Saved video",
            page_url="https://example.test/video/saved-video/",
            thumb="https://example.test/thumb.jpg",
            qualities=[Quality(label="720", height=720, signed_url="https://cdn.test/video")],
        )
        headers = {"X-API-Key": "user-key-one"}
        with patch.object(main, "get_info", new=AsyncMock(return_value=info)):
            created = await self.client.post("/api/playlists", headers=headers, json={"name": "Later"})
            playlist_id = created.json()["id"]
            added = await self.client.post(
                f"/api/playlists/{playlist_id}/items",
                headers=headers,
                json={"target": "saved-video"},
            )
            favorited = await self.client.post(
                "/api/favorites",
                headers=headers,
                json={"target": "saved-video"},
            )
        self.assertEqual(added.status_code, 200)
        self.assertEqual(favorited.status_code, 200)
        playlist = await self.client.get(f"/api/playlists/{playlist_id}", headers=headers)
        favorites = await self.client.get("/api/favorites", headers=headers)
        self.assertEqual(playlist.json()["items"][0]["video_id"], "4455")
        self.assertEqual(favorites.json()["items"][0]["video_id"], "4455")

        removed = await self.client.delete(
            f"/api/playlists/{playlist_id}/items/4455",
            headers=headers,
        )
        self.assertEqual(removed.status_code, 200)
        self.assertEqual((await self.client.get(
            f"/api/playlists/{playlist_id}",
            headers=headers,
        )).json()["items"], [])

    async def test_browse_filters_and_sorting_apply_to_current_page(self) -> None:
        source_items = [
            {
                "slug": "z-video", "title": "Z video", "categories": ["Drama"], "tags": ["tag-two"],
                "duration_seconds": 90, "uploaded_at": "2026-03-01",
            },
            {
                "slug": "a-video", "title": "A video", "categories": ["Drama"], "tags": ["tag-two"],
                "duration_seconds": 65, "uploaded_at": "2026-02-01",
            },
            {
                "slug": "other", "title": "Other", "categories": ["Comedy"], "tags": ["tag-two"],
                "duration_seconds": 70, "uploaded_at": "2026-02-20",
            },
        ]
        with patch.object(
            main.resolver,
            "browse",
            new=AsyncMock(return_value={"page": 1, "query": None, "count": 3, "items": source_items}),
        ):
            response = await self.client.get(
                "/api/browse",
                params={
                    "category": "Drama", "tag": "tag-two", "duration_min": 60,
                    "duration_max": 80, "uploaded_after": "2026-01-01", "sort": "title", "limit": 1,
                },
                headers={"X-API-Key": "user-key-one"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["items"][0]["slug"], "a-video")
        self.assertEqual(response.json()["returned"], 1)

    def test_listing_parser_extracts_available_filter_metadata(self) -> None:
        html = (
            '<a class="thumb" href="/video/example/" title="Example" '
            'data-categories="Drama, Series" data-tags="tag-one|tag-two" '
            'data-duration="01:02:03" data-date="2026-06-07"></a>'
        )
        item = parse_listing(html)[0]
        self.assertEqual(item["categories"], ["Drama", "Series"])
        self.assertEqual(item["tags"], ["tag-one", "tag-two"])
        self.assertEqual(item["duration_seconds"], 3723)
        self.assertEqual(item["uploaded_at"], "2026-06-07")

    async def test_async_batch_helper_saves_completed_download(self) -> None:
        output = Path(self.temp.name) / "downloads"
        with patch("felixdl.async_client.httpx.AsyncClient", FakeAsyncClient):
            results = await async_batch_download(
                ["example"],
                api_url="https://api.test",
                api_key="client-key",
                output_dir=output,
            )
        self.assertTrue(results[0]["ok"])
        self.assertEqual(Path(results[0]["path"]).read_bytes(), b"hello")
        self.assertFalse(Path(results[0]["path"] + ".part").exists())

    async def test_async_batch_callback_failure_cleans_partial_and_keeps_batch_result(self) -> None:
        output = Path(self.temp.name) / "callback-failure"

        def fail_progress(_target: str, _received: int, _total: int | None) -> None:
            raise RuntimeError("progress callback failed")

        with patch("felixdl.async_client.httpx.AsyncClient", FakeAsyncClient):
            results = await async_batch_download(
                ["example"],
                api_url="https://api.test",
                api_key="client-key",
                output_dir=output,
                progress=fail_progress,
            )

        self.assertFalse(results[0]["ok"])
        self.assertIn("progress callback failed", results[0]["error"])
        self.assertEqual(list(output.glob("*.part")), [])

