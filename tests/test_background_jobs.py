import io
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from fastapi.responses import Response
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import database
from app.jobs import scheduler
from app.models.api_key import ApiKey
from app.models.channel import TelegramChannel
from app.models.media import Category, FileType, Media
from app.models.user import User, UserRole
from app.routers import channels
from main import app


class BackgroundJobTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(database.Base.metadata.create_all)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
        self.enterContext(patch.object(database, "async_session_factory", self.sessions))
        async with self.sessions.begin() as db:
            db.add(User(id=1, username="admin", email="admin@example.com",
                        hashed_password="unused", role=UserRole.admin))

    async def test_source_rotation_and_sensitive_previews(self):
        async with self.sessions.begin() as db:
            db.add_all([Category(id=1, name="Birds", slug="birds"),
                        Category(id=2, name="Adult", slug="adult")])
            for cid in range(1, 5):
                db.add(TelegramChannel(id=cid, username=f"source{cid}"))
            for mid, cid in enumerate([1, 1, 1, 1, 2, 3, 4], start=1):
                db.add(Media(id=mid, owner_id=1, category_id=2 if cid == 4 else 1,
                             source_channel_id=cid, telegram_message_id=mid,
                             telegram_channel_id=cid, telegram_file_id=str(mid),
                             cdn_url="https://cdn4.telesco.pe/test", title="Photo",
                             file_type=FileType.image))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            url = "/api/feed/latest?category=birds&seed=123&per_page=3"
            first = (await client.get(url)).json()["items"]
            self.assertEqual({m["source_username"] for m in first}, {"source1", "source2", "source3"})
            second = (await client.get(url + "&page=2")).json()["items"]
            self.assertEqual(len({m["id"] for m in first + second}), 6)
            general = (await client.get("/api/feed/latest")).json()["items"]
            self.assertEqual(len(general), 6)
            adult = (await client.get("/api/feed/latest?category=adult")).json()["items"]
            self.assertEqual([m["is_nsfw"] for m in adult], [True])
            buf = io.BytesIO()
            Image.new("RGB", (400, 200), "blue").save(buf, "JPEG")
            synthetic = buf.getvalue()
            with patch("app.routers.media.telegram_photo_response",
                       new=AsyncMock(return_value=Response(synthetic, media_type="image/jpeg"))):
                preview = await client.get(adult[0]["thumbnail"])
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(preview.headers["cache-control"], "private, no-store")
                self.assertEqual(Image.open(io.BytesIO(preview.content)).size, (160, 80))
                self.assertNotEqual(preview.content, synthetic)
                full = await client.get(adult[0]["stream_url"])
                self.assertEqual(full.content, synthetic)

    async def test_trending_after_sqlite_timestamp_round_trip(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        async with self.sessions.begin() as db:
            for mid, hours_old in [(1, 4), (2, 0), (3, 4)]:
                db.add(Media(id=mid, owner_id=1, telegram_message_id=mid, telegram_channel_id=123,
                             telegram_file_id=str(mid), title="Photo", file_type=FileType.image,
                             created_at=now - timedelta(hours=hours_old), like_count=2,
                             view_count=3, bookmark_count=1, is_deleted=(mid == 3)))
        with patch.object(scheduler, "datetime") as clock:
            clock.now.return_value = now
            await scheduler._update_trending_scores()
        async with self.sessions() as db:
            scores = (await db.scalars(select(Media.trending_score).order_by(Media.id))).all()
            self.assertEqual(scores, [round(11 / 4**1.2, 4), 11, 0])

    async def test_pro_sync_imports_active_channel_and_advances_cursor(self):
        async with self.sessions.begin() as db:
            db.add_all([
                TelegramChannel(id=1, username="active"),
                TelegramChannel(id=2, username="inactive", is_active=False),
            ])
            for tier in ("free", "pro"):
                db.add(ApiKey(user_id=1, name=tier, tier=tier, key_prefix=tier,
                              key_hash=ApiKey.hash_key(tier)))

        storage = AsyncMock()
        storage._get_client.side_effect = RuntimeError("No Telethon session")
        storage.fetch_channel_images.side_effect = [[dict(
            message_id=42, channel_id=0, caption="Photo", mime_type="image/jpeg",
            width=100, height=100, cdn_url="https://example.com/photo.jpg",
        )], []]
        with patch.object(channels, "get_storage_provider", return_value=storage):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                path = "/api/v1/channel/sync"
                denied = await client.post(path, headers={"X-API-Key": "free"})
                self.assertEqual(denied.status_code, 403)
                storage.fetch_channel_images.assert_not_awaited()
                job_ids = set()
                for cursor in (0, 42):
                    response = await client.post(path, headers={"X-API-Key": "pro"})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["status"], "queued")
                    job_ids.add(response.json()["job_id"])
                    storage.fetch_channel_images.assert_awaited_with(
                        channel_username="active", limit=120, min_id=cursor
                    )
                self.assertEqual(len(job_ids), 2)

        async with self.sessions() as db:
            photo = (await db.scalars(select(Media))).one()
            self.assertEqual((photo.source_channel_id, photo.telegram_message_id), (1, 42))
            self.assertEqual((await db.get(TelegramChannel, 1)).image_count, 1)
            self.assertIsNone((await db.get(TelegramChannel, 2)).last_synced_at)
