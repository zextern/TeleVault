import asyncio
import io
import secrets
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from httpx import ASGITransport, AsyncClient
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import database
from app.auth import create_access_token
from app.config import Settings, get_settings
from app.models.api_key import ApiKey, Webhook
from app.models.channel import TelegramChannel
from app.models.collection import Collection, CollectionItem, Folder, FolderItem
from app.models.media import Category, ChannelType, FileType, Media, MediaTag, Tag
from app.models.user import User, UserRole
from app.routers import channels, public_api
from app.storage import telegram
from app.storage.base import StorageResult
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

    def test_signing_key_required_in_both_modes(self):
        for debug in (True, False):
            for key in ("", "short", "dev-secret-key-change-in-production", "replace-with-32-plus-char-random-secret"):
                with self.subTest(debug=debug, key=key), self.assertRaises(ValidationError):
                    Settings(_env_file=None, debug=debug, secret_key=key)
            Settings(_env_file=None, debug=debug, secret_key=secrets.token_urlsafe(48))

    async def test_suspension_blocks_existing_api_key(self):
        async with self.sessions.begin() as db:
            db.add(ApiKey(user_id=1, name="key", key_prefix="key", key_hash=ApiKey.hash_key("key")))
        headers = {"X-API-Key": "key"}
        self.assertEqual((await self.client.get("/api/keys/verify", headers=headers)).status_code, 200)
        async with self.sessions.begin() as db:
            (await db.get(User, 1)).is_active = False
        self.assertEqual((await self.client.get("/api/keys/verify", headers=headers)).status_code, 401)

    async def test_uploads_validate_files_and_skip_legacy_webhooks(self):
        async with self.sessions.begin() as db:
            db.add(ApiKey(user_id=1, name="key", tier="starter", key_prefix="key", key_hash=ApiKey.hash_key("key")))
            db.add(Webhook(user_id=1, event_type="upload", url="https://example.invalid/events"))
        api_headers = {"X-API-Key": "key"}
        registration = await self.client.post("/api/v1/webhooks/register", headers=api_headers,
                                              params={"url": "https://example.invalid/events", "event_type": "upload"})
        self.assertEqual(registration.status_code, 403)
        image = io.BytesIO()
        Image.new("RGB", (12, 12)).save(image, "PNG")
        storage = AsyncMock()
        storage.upload_file.return_value = StorageResult("1", 1, 100, "public", None, 12, 12, None, 32, "image/png")
        with patch("app.routers.media.get_storage_provider", return_value=storage), patch.object(
            public_api, "get_storage_provider", return_value=storage
        ), patch("app.routers.public_api.httpx.AsyncClient") as outbound:
            for path, headers in [("/api/v1/upload", api_headers), ("/api/media/upload", self.auth(1))]:
                for filename, content, mime in [("note.txt", b"hello", "text/html; charset=utf-8"),
                                                ("picture.png", b"invalid photo", "image/png")]:
                    response = await self.client.post(path, headers=headers, data={"title": "test"},
                                                      files={"file": (filename, content, mime)})
                    self.assertEqual(response.status_code, 415)
                accepted = await self.client.post(path, headers=headers, data={"title": "test"},
                                                  files={"file": ("photo.png", image.getvalue(), "image/png")})
                self.assertEqual(accepted.status_code, 201, accepted.text)
            self.assertEqual(storage.upload_file.await_count, 2)
            outbound.assert_not_called()

    async def test_upload_size_limit_with_declared_and_streamed_bodies(self):
        limit = get_settings().max_upload_request_bytes
        for path in ("/api/media/upload", "/api/v1/upload"):
            req = self.client.build_request("POST", path, files={"file": ("a.txt", b"test")})
            req.headers["Content-Length"] = str(limit + 1)
            self.assertEqual((await self.client.send(req)).status_code, 413)

            # A normal streamed form with a file that crosses the route limit.
            prefix, suffix = (await req.aread()).split(b"test", 1)
            async def chunks():
                yield prefix
                chunk = bytes(64 * 1024)
                for _ in range(limit // len(chunk) + 1):
                    yield chunk
                yield suffix

            streamed = await self.client.post(path, content=chunks(), headers={"Content-Type": req.headers["Content-Type"]})
            self.assertEqual(streamed.status_code, 413, streamed.text)

        with patch("app.services.uploads.get_settings", return_value=SimpleNamespace(max_upload_bytes=3)):
            response = await self.client.post("/api/media/upload", headers=self.auth(1), data={"title": "test"},
                                              files={"file": ("photo.txt", b"over", "text/plain")})
            self.assertEqual(response.status_code, 413)

    async def test_invalid_legacy_thumbnail_returns_fixed_image(self):
        async with self.sessions.begin() as db:
            db.add(Media(id=12, owner_id=1, telegram_file_id="12", telegram_channel_id=10, telegram_message_id=12,
                         title="Legacy", file_type=FileType.image, mime_type="text/html"))
        storage = AsyncMock()
        storage.download_thumb.return_value = b"undecodable legacy thumbnail"
        with patch("app.routers.media.get_storage_provider", return_value=storage):
            response = await self.client.get("/api/media/12/thumb")
        self.assertEqual(response.headers["Content-Type"], "image/gif")
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertIn("sandbox", response.headers["Content-Security-Policy"])
        with Image.open(io.BytesIO(response.content)) as preview:
            preview.load()
            self.assertEqual(preview.size, (1, 1))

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
