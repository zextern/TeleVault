import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import database
from app.auth import create_access_token
from app.models.api_key import ApiKey
from app.models.channel import TelegramChannel
from app.models.collection import Collection, CollectionItem, Folder, FolderItem
from app.models.media import Category, ChannelType, FileType, Media, MediaTag, Tag
from app.models.user import User, UserRole
from app.routers import channels, public_api
from app.storage import telegram
from main import app


class MediaIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(database.Base.metadata.create_all)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
        self.enterContext(patch.object(database, "async_session_factory", self.sessions))
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )
        async with self.sessions.begin() as db:
            db.add_all([
                User(id=1, username="owner", email="owner@example.com", hashed_password="unused"),
                User(id=2, username="other", email="other@example.com", hashed_password="unused"),
                User(id=3, username="admin", email="admin@example.com", hashed_password="unused",
                     role=UserRole.admin),
            ])

    @staticmethod
    def auth(user_id):
        token = create_access_token({"sub": str(user_id)})
        return {"Authorization": f"Bearer {token}"}

    async def test_preview_imports_use_source_and_survive_retries(self):
        async with self.sessions.begin() as db:
            db.add_all([
                TelegramChannel(id=1, username="first"),
                TelegramChannel(id=2, username="second"),
                Media(id=10, owner_id=1, source_channel_id=1, telegram_message_id=7,
                      telegram_channel_id=0, telegram_file_id="7", title="Existing photo",
                      file_type=FileType.image),
            ])

        telegram_ids = {"first": 0, "second": 0}

        async def fetch_images(channel_username, **kwargs):
            item = dict(message_id=7, channel_id=telegram_ids[channel_username],
                        caption="Fixture", mime_type="image/jpeg", width=10, height=10,
                        cdn_url=f"https://cdn4.telesco.pe/{channel_username}.jpg")
            return [item, item.copy()]

        storage = SimpleNamespace(fetch_channel_images=fetch_images,
                                  _get_client=AsyncMock(side_effect=RuntimeError))
        with patch.object(channels, "get_storage_provider", return_value=storage):
            await channels._do_sync(1)
            await asyncio.gather(channels._do_sync(2), channels._do_sync(2))
            telegram_ids["first"] = 123
            await channels._do_sync(1)
            telegram_ids["first"] = 0
            await channels._do_sync(1)

        async with self.sessions() as db:
            rows = (await db.scalars(select(Media).order_by(Media.source_channel_id))).all()
            self.assertEqual(len(rows), 2)
            first, second = rows
            self.assertEqual((first.id, first.telegram_channel_id), (10, 123))
            self.assertEqual((second.source_channel_id, second.telegram_channel_id), (2, 0))
            self.assertTrue(first.cdn_url.endswith("/first.jpg"))
            self.assertTrue(second.cdn_url.endswith("/second.jpg"))

    async def test_private_media_stays_out_of_public_reads_and_caches(self):
        async with self.sessions.begin() as db:
            db.add_all([
                Category(id=1, name="Photos", slug="photos"),
                Tag(id=1, name="Hidden", slug="hidden"),
                Media(id=1, owner_id=1, category_id=1, telegram_message_id=7, telegram_channel_id=100,
                      telegram_file_id="7", title="Public photo", file_type=FileType.image),
                Media(id=2, owner_id=1, category_id=1, telegram_message_id=7, telegram_channel_id=200,
                      telegram_file_id="7", title="Private photo", file_type=FileType.image,
                      channel_type=ChannelType.private),
                MediaTag(media_id=2, tag_id=1),
                Collection(id=1, owner_id=1, title="Mixed", is_public=True, item_count=2),
                Collection(id=2, owner_id=1, title="Private collection", is_public=False),
                CollectionItem(collection_id=1, media_id=1),
                CollectionItem(collection_id=1, media_id=2),
                Folder(id=1, owner_id=1, name="Personal"),
                FolderItem(folder_id=1, media_id=2),
                ApiKey(user_id=1, name="Owner", key_prefix="owner", key_hash=ApiKey.hash_key("owner")),
                ApiKey(user_id=2, name="Other", key_prefix="other", key_hash=ApiKey.hash_key("other")),
            ])

        for path in ["/api/categories/photos", "/api/users/owner/media", "/api/collections/1/items"]:
            with self.subTest(path=path):
                response = await self.client.get(path, headers=self.auth(2))
                self.assertEqual(response.status_code, 200)
                self.assertEqual([item["id"] for item in response.json()["items"]], [1])
        self.assertEqual((await self.client.get("/api/collections/1")).json()["item_count"], 1)
        self.assertEqual((await self.client.get("/api/collections/2/items")).status_code, 404)
        self.assertEqual((await self.client.get("/api/folders/1/items")).status_code, 401)
        self.assertEqual((await self.client.get("/api/folders/1/items", headers=self.auth(2))).status_code, 404)
        self.assertEqual((await self.client.get("/api/search/tags/autocomplete?q=Hidden")).json(), [])
        self.assertEqual((await self.client.get("/api/tags/hidden")).status_code, 404)
        self.assertEqual((await self.client.get("/api/media/2/comments")).status_code, 403)
        self.assertEqual((await self.client.get("/api/media/2/thumb")).status_code, 403)
        self.assertEqual((await self.client.get("/api/media/1/related")).json(), [])
        self.assertEqual((await self.client.get("/api/sync/status")).json()["total_images"], 1)

        for user_id in (1, 3):
            response = await self.client.get("/api/media/2", headers=self.auth(user_id))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        owner_collection = await self.client.get("/api/collections/1/items", headers=self.auth(1))
        self.assertEqual(owner_collection.json()["total"], 2)
        self.assertEqual(owner_collection.headers["Cache-Control"], "private, no-store")

        download = AsyncMock(return_value=b"private image fixture")
        with patch.object(public_api, "get_storage_provider",
                          return_value=SimpleNamespace(download_file=download)):
            denied = await self.client.get("/api/v1/file/2", headers={"X-API-Key": "other"})
            self.assertEqual(denied.status_code, 404)
            download.assert_not_awaited()
            allowed = await self.client.get("/api/v1/file/2", headers={"X-API-Key": "owner"})
            self.assertEqual(allowed.content, b"private image fixture")
            self.assertEqual(allowed.headers["Cache-Control"], "private, no-store")

    async def test_private_upload_requires_a_separate_destination(self):
        provider = telegram.TelegramStorageProvider()
        for private_channel_id in (0, 100):
            with self.subTest(private_channel_id=private_channel_id):
                settings = SimpleNamespace(telegram_private_channel_id=private_channel_id,
                                           telegram_public_channel_id=100)
                with patch.object(telegram, "settings", settings), patch.object(
                    provider, "_get_client", new_callable=AsyncMock
                ) as get_client:
                    with self.assertRaises(RuntimeError):
                        await provider.upload_file(b"fixture", "photo.jpg", is_private=True)
                    get_client.assert_not_awaited()

        destination = Mock(spec=telegram.Channel, username="public_channel", usernames=[])
        client = SimpleNamespace(get_entity=AsyncMock(return_value=destination), send_file=AsyncMock())
        settings = SimpleNamespace(telegram_private_channel_id=200, telegram_public_channel_id=100)
        with patch.object(telegram, "settings", settings), patch.object(
            provider, "_get_client", new=AsyncMock(return_value=client)
        ):
            with self.assertRaises(RuntimeError):
                await provider.upload_file(b"fixture", "photo.jpg", is_private=True)
            client.send_file.assert_not_awaited()

            destination.username = None
            client.send_file.return_value = SimpleNamespace(id=7)
            with patch.object(provider, "_parse_message") as parse_message:
                await provider.upload_file(b"fixture", "photo.jpg", is_private=True)
                self.assertIs(client.send_file.await_args.args[0], destination)
                parse_message.assert_called_once_with(client.send_file.return_value, 200, "private")
