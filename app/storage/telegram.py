from __future__ import annotations

import asyncio
import io
import logging
import mimetypes
from typing import Any

from telethon import TelegramClient
from telethon.tl.types import (
    Channel,
    DocumentAttributeFilename,
    DocumentAttributeImageSize,
    DocumentAttributeVideo,
    Message,
    MessageMediaDocument,
    MessageMediaPhoto,
    Photo,
    Document,
)

from app.config import get_settings
from app.storage.base import StorageProvider, StorageResult

log = logging.getLogger(__name__)
settings = get_settings()

_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp", "image/bmp"}
_VIDEO_MIMES = {
    "video/mp4", "video/mpeg", "video/quicktime",
    "video/x-msvideo", "video/webm", "video/x-matroska",
}

# Upload timeout in seconds (10 min for large files)
UPLOAD_TIMEOUT = 600


class TelegramStorageProvider(StorageProvider):
    """
    Uploads files to Telegram channels via Telethon MTProto.

    IMPORTANT: Run `python connect_telegram.py` once before starting the server
    to authorize the session. The server will NOT prompt for OTP — it will raise
    if the session file is missing/unauthorized.
    """

    def __init__(self) -> None:
        self._client: TelegramClient | None = None
        self._lock = asyncio.Lock()
        self._dl_sem = asyncio.Semaphore(4)

    # ------------------------------------------------------------------ #
    # Lifecycle                                                            #
    # ------------------------------------------------------------------ #

    async def _get_client(self) -> TelegramClient:
        """Return a connected, authorized client. Never blocks for OTP."""
        async with self._lock:
            if self._client is None:
                self._client = TelegramClient(
                    settings.telegram_session_name,
                    settings.telegram_api_id,
                    settings.telegram_api_hash,
                )

            if not self._client.is_connected():
                await self._client.connect()
                log.info("Telethon: reconnected.")

            # If no credentials configured at all, skip auth check gracefully
            if not settings.telegram_api_id:
                raise RuntimeError(
                    "Telegram API credentials not configured. "
                    "Set TELEGRAM_API_ID, TELEGRAM_API_HASH in .env"
                )

            if not await self._client.is_user_authorized():
                raise RuntimeError(
                    "Telegram session is not authorized. "
                    "Run `python connect_telegram.py` first."
                )

        return self._client

    async def fetch_channel_images(
        self,
        channel_username: str,
        limit: int = 100,
        min_id: int = 0,
    ) -> list[dict]:
        """Scrape image metadata + direct CDN URLs from t.me/s/<channel>.

        Uses the public Telegram web preview — no MTProto download, no bytes
        stored locally. Each result contains a `cdn_url` (full-size CDN image
        URL served directly to the browser) and a `thumbnail_data_uri` (None —
        the CDN URL is used for both thumbnail and full-size display).

        Falls back to Telethon metadata-only if the channel has no web preview.
        """
        import asyncio
        import re
        from urllib.request import Request, urlopen
        from urllib.error import URLError, HTTPError

        _HEADERS = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        }

        def _fetch_html(url: str) -> str:
            req = Request(url, headers=_HEADERS)
            with urlopen(req, timeout=20) as resp:
                return resp.read().decode("utf-8", "ignore")

        def _extract_bg_url(style: str | None) -> str | None:
            if not style:
                return None
            m = re.search(r"url\('([^']+)'\)", style)
            return m.group(1) if m else None

        def _scrape_page(url: str) -> tuple[list[dict], str | None, bool, bool]:
            """Fetch one page of t.me/s/<channel>, return (items, next_url, hit_min_id, saw_any_post)."""
            try:
                from bs4 import BeautifulSoup
            except ImportError:
                raise RuntimeError("BeautifulSoup4 is required. pip install beautifulsoup4")

            html = _fetch_html(url)
            soup = BeautifulSoup(html, "html.parser")

            items = []
            hit_min_id = False
            saw_any_post = False
            for wrap in soup.select(".tgme_widget_message_wrap"):
                msg_node = wrap.select_one(".tgme_widget_message")
                if not msg_node:
                    continue
                post_id_str = msg_node.get("data-post", "")
                if "/" not in post_id_str:
                    continue
                try:
                    msg_id = int(post_id_str.split("/")[-1])
                except ValueError:
                    continue

                saw_any_post = True

                # Skip already-seen messages (incremental sync) and stop backward crawl
                if min_id > 0 and msg_id <= min_id:
                    hit_min_id = True
                    continue

                # Photo
                photo_wrap = wrap.select_one(".tgme_widget_message_photo_wrap")
                if not photo_wrap:
                    continue
                cdn_url = _extract_bg_url(photo_wrap.get("style"))
                if not cdn_url or not cdn_url.startswith("http"):
                    continue

                # Caption / title
                text_node = wrap.select_one(".tgme_widget_message_text")
                caption = text_node.get_text(" ", strip=True) if text_node else ""

                items.append({
                    "message_id":         msg_id,
                    "channel_id":         None,   # filled in below from entity
                    "mime_type":          "image/jpeg",
                    "width":              None,
                    "height":             None,
                    "caption":            caption,
                    "cdn_url":            cdn_url,
                    "thumbnail_data_uri": None,   # CDN URL used directly
                })

            # Next-page link (points to older messages: ?before=<id>)
            nxt = soup.select_one('a.tme_messages_more[href*="before="]')
            next_url = None
            if nxt and not hit_min_id:
                href = nxt.get("href", "").strip()
                m_before = re.search(r"before=(\d+)", href)
                if m_before and min_id > 0 and int(m_before.group(1)) <= min_id:
                    hit_min_id = True
                else:
                    if href.startswith("/"):
                        next_url = f"https://t.me{href}"
                    elif href.startswith("http"):
                        next_url = href

            return items, next_url, hit_min_id, saw_any_post

        # ── Try HTML scraping first (no credentials needed) ──────────────
        results: list[dict] = []
        channel_id: int | None = None

        try:
            page_url: str | None = f"https://t.me/s/{channel_username}"
            pages_fetched = 0
            max_pages = 50  # safety cap

            while page_url and len(results) < limit and pages_fetched < max_pages:
                # Run blocking HTTP in a thread so we don't block the event loop
                page_items, next_url, hit_min_id, saw_any_post = await asyncio.get_event_loop().run_in_executor(
                    None, _scrape_page, page_url
                )
                pages_fetched += 1

                if pages_fetched == 1 and not saw_any_post and not next_url:
                    # Channel has no public web preview — fall through to Telethon
                    raise RuntimeError("no_web_preview")

                results.extend(page_items)
                page_url = None if hit_min_id else next_url

                # Stop as soon as we have enough
                if len(results) >= limit:
                    results = results[:limit]
                    break

            # Resolve the numeric channel_id via Telethon (needed for DB FK).
            # This is a single lightweight API call — no media download.
            try:
                client = await self._get_client()
                entity = await client.get_entity(channel_username)
                channel_id = entity.id
            except Exception:
                # If Telethon isn't configured, use 0 as placeholder.
                channel_id = 0

            # Patch channel_id into every result
            for r in results:
                r["channel_id"] = channel_id

            log.info(
                "HTML scrape @%s: %d images with direct CDN URLs (pages=%d)",
                channel_username, len(results), pages_fetched,
            )
            return results

        except RuntimeError as exc:
            if "no_web_preview" not in str(exc):
                raise
            log.info(
                "@%s has no web preview — falling back to Telethon metadata sync",
                channel_username,
            )

        # ── Telethon fallback (metadata-only, no CDN URL) ─────────────────
        import base64
        from telethon.tl.types import InputMessagesFilterPhotos, PhotoSize

        try:
            from telethon.tl.types import PhotoStripped
        except ImportError:
            try:
                from telethon.tl.types import PhotoStrippedSize as PhotoStripped
            except ImportError:
                PhotoStripped = None

        client = await self._get_client()
        entity = await client.get_entity(channel_username)
        channel_id = entity.id

        async for message in client.iter_messages(
            entity,
            limit=limit,
            min_id=min_id,
            filter=InputMessagesFilterPhotos,
            reverse=False,
        ):
            if not message.photo:
                continue
            try:
                photo = message.photo
                sizes = photo.sizes or []

                dim_sizes = [s for s in sizes if hasattr(s, "w") and hasattr(s, "h")]
                if dim_sizes:
                    largest = max(dim_sizes, key=lambda s: s.w * s.h)
                    width, height = largest.w, largest.h
                else:
                    width = height = None

                thumb_uri = None
                for s in sizes:
                    if PhotoStripped is not None and isinstance(s, PhotoStripped):
                        raw = s.bytes
                        if len(raw) >= 3:
                            full = (
                                b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01"
                                b"\x00\x00\x01\x00\x01\x00\x00" + raw[3:]
                            )
                            thumb_uri = (
                                "data:image/jpeg;base64,"
                                + base64.b64encode(full).decode()
                            )
                        break
                    elif isinstance(s, PhotoSize) and getattr(s, "type", "") == "s":
                        if hasattr(s, "bytes") and s.bytes:
                            thumb_uri = (
                                "data:image/jpeg;base64,"
                                + base64.b64encode(s.bytes).decode()
                            )
                        break

                results.append({
                    "message_id":         message.id,
                    "channel_id":         channel_id,
                    "mime_type":          "image/jpeg",
                    "width":              width,
                    "height":             height,
                    "caption":            message.text or "",
                    "cdn_url":            None,   # not available via Telethon
                    "thumbnail_data_uri": thumb_uri,
                })
            except Exception:
                continue

        log.info(
            "Telethon fallback @%s: %d images (no CDN URLs)",
            channel_username, len(results),
        )
        return results

    async def close(self) -> None:
        if self._client and self._client.is_connected():
            await self._client.disconnect()
            log.info("Telethon client disconnected.")

    # ------------------------------------------------------------------ #
    # Upload                                                               #
    # ------------------------------------------------------------------ #

    async def upload_file(
        self,
        file_bytes: bytes,
        filename: str,
        mime_type: str | None = None,
        is_private: bool = False,
    ) -> StorageResult:
        channel_type = "private" if is_private else "public"
        channel_id = (
            settings.telegram_private_channel_id if is_private else settings.telegram_public_channel_id
        )
        if not channel_id:
            raise RuntimeError(
                f"No {channel_type} Telegram channel configured. "
                f"Set TELEGRAM_{channel_type.upper()}_CHANNEL_ID in .env"
            )
        if is_private and channel_id == settings.telegram_public_channel_id:
            raise RuntimeError("Private uploads require a separate Telegram channel.")

        client = await self._get_client()
        destination = channel_id
        if is_private:
            destination = await client.get_entity(channel_id)
            if (
                not isinstance(destination, Channel)
                or destination.username
                or any(alias.active for alias in (destination.usernames or []))
            ):
                raise RuntimeError("Private uploads require a Telegram channel without a public username.")

        if not mime_type:
            mime_type, _ = mimetypes.guess_type(filename)

        # ── choose send strategy ────────────────────────────────────────
        # force_document=False → Telegram handles as photo/video (compressed)
        # force_document=True  → sent as raw file (no compression)
        force_document = True
        if mime_type in _IMAGE_MIMES:
            force_document = False   # photos
        elif mime_type in _VIDEO_MIMES:
            force_document = False   # videos (Telegram streams them)

        buf = io.BytesIO(file_bytes)
        buf.name = filename

        size_mb = len(file_bytes) / 1024 / 1024
        log.info(
            "Uploading '%s' (%.2f MB, %s) → channel %d [%s]",
            filename, size_mb, mime_type, channel_id, channel_type,
        )

        # ── send with timeout ───────────────────────────────────────────
        try:
            message: Message = await asyncio.wait_for(
                client.send_file(
                    destination,
                    buf,
                    caption=f"#televault {filename}",
                    force_document=force_document,
                    attributes=[DocumentAttributeFilename(filename)] if force_document else [],
                    progress_callback=_make_progress_logger(filename, len(file_bytes)),
                ),
                timeout=UPLOAD_TIMEOUT,
            )
        except asyncio.TimeoutError:
            raise RuntimeError(
                f"Upload timed out after {UPLOAD_TIMEOUT}s. "
                "The file may be too large or your connection is slow."
            )

        log.info("Upload complete: message_id=%d", message.id)
        return self._parse_message(message, channel_id, channel_type)

    # ------------------------------------------------------------------ #
    # Delete                                                               #
    # ------------------------------------------------------------------ #

    async def delete_file(self, message_id: int, channel_id: int) -> bool:
        try:
            client = await self._get_client()
            await client.delete_messages(channel_id, [message_id])
            log.info("Deleted message %d from channel %d", message_id, channel_id)
            return True
        except Exception as exc:
            log.error("Failed to delete message %d: %s", message_id, exc)
            return False

    # ------------------------------------------------------------------ #
    # Download                                                             #
    # ------------------------------------------------------------------ #

    async def download_file(self, message_id: int, channel_id: int) -> bytes:
        """Stream a file directly from Telegram (source channel) to the caller.
        No disk storage involved — bytes flow from Telegram -> RAM -> HTTP response.
        """
        async with self._dl_sem:
            last_exc: Exception | None = None
            for attempt in range(2):
                try:
                    client = await self._get_client()
                    message = await client.get_messages(channel_id, ids=message_id)
                    if not message or not message.media:
                        raise RuntimeError(f"Message {message_id} has no downloadable media.")

                    buf = io.BytesIO()
                    await asyncio.wait_for(
                        client.download_media(message, file=buf),
                        timeout=60,
                    )
                    buf.seek(0)
                    data = buf.read()
                    if not data:
                        raise RuntimeError(f"Empty download for message {message_id}.")
                    log.info("Streamed %d bytes for message %d from channel %d", len(data), message_id, channel_id)
                    return data
                except Exception as exc:
                    last_exc = exc
                    if attempt == 0 and "no downloadable media" not in str(exc):
                        await asyncio.sleep(0.5)
                        continue
                    raise RuntimeError(f"Could not retrieve message {message_id}: {exc}") from exc
            raise RuntimeError(f"Could not retrieve message {message_id}: {last_exc}")

    async def download_thumb(self, message_id: int, channel_id: int) -> bytes:
        """Stream a fast medium-resolution thumbnail (320-800px) from Telegram."""
        async with self._dl_sem:
            last_exc: Exception | None = None
            for attempt in range(2):
                try:
                    client = await self._get_client()
                    message = await client.get_messages(channel_id, ids=message_id)
                    if not message or not message.media:
                        raise RuntimeError(f"Message {message_id} has no downloadable media.")

                    chosen_thumb = None
                    photo = getattr(message, "photo", None)
                    sizes = getattr(photo, "sizes", None) if photo else None
                    if sizes:
                        by_type = {getattr(s, "type", None): s for s in sizes if getattr(s, "type", None)}
                        chosen_thumb = by_type.get("x") or by_type.get("m")

                    buf = io.BytesIO()
                    await asyncio.wait_for(
                        client.download_media(message, file=buf, thumb=chosen_thumb),
                        timeout=30,
                    )
                    buf.seek(0)
                    data = buf.read()
                    if not data and chosen_thumb is not None:
                        buf = io.BytesIO()
                        await asyncio.wait_for(
                            client.download_media(message, file=buf),
                            timeout=45,
                        )
                        buf.seek(0)
                        data = buf.read()
                    if not data:
                        raise RuntimeError(f"Empty thumb download for message {message_id}.")
                    return data
                except Exception as exc:
                    last_exc = exc
                    if attempt == 0 and "no downloadable media" not in str(exc):
                        await asyncio.sleep(0.5)
                        continue
                    raise RuntimeError(f"Could not retrieve thumb for message {message_id}: {exc}") from exc
            raise RuntimeError(f"Could not retrieve thumb for message {message_id}: {last_exc}")

    async def get_file_download_url(self, file_id: str) -> str | None:
        # Telethon does not expose public HTTP URLs — served via /api/media/{id}/download
        return None

    # ------------------------------------------------------------------ #
    # Parse                                                                #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _parse_message(
        message: Message, channel_id: int, channel_type: str
    ) -> StorageResult:
        file_id: str = ""
        thumb: str | None = None
        width: int | None = None
        height: int | None = None
        duration: float | None = None
        file_size: int = 0
        mime_type: str | None = None

        media = message.media

        if isinstance(media, MessageMediaPhoto) and isinstance(media.photo, Photo):
            photo = media.photo
            file_id = str(photo.id)
            file_size = getattr(photo, "file_size", 0) or 0
            if photo.sizes:
                largest = sorted(
                    [s for s in photo.sizes if hasattr(s, "w") and hasattr(s, "h")],
                    key=lambda s: getattr(s, "w", 0),
                    reverse=True,
                )
                if largest:
                    width = getattr(largest[0], "w", None)
                    height = getattr(largest[0], "h", None)

        elif isinstance(media, MessageMediaDocument) and isinstance(media.document, Document):
            doc = media.document
            file_id = str(doc.id)
            file_size = doc.size or 0
            mime_type = doc.mime_type

            for attr in doc.attributes:
                if isinstance(attr, DocumentAttributeImageSize):
                    width = attr.w
                    height = attr.h
                elif isinstance(attr, DocumentAttributeVideo):
                    width = attr.w
                    height = attr.h
                    duration = attr.duration

        return StorageResult(
            telegram_file_id=file_id,
            telegram_message_id=message.id,
            telegram_channel_id=channel_id,
            channel_type=channel_type,
            thumbnail=thumb,
            width=width,
            height=height,
            duration=duration,
            file_size=file_size,
            mime_type=mime_type,
        )


def _make_progress_logger(filename: str, total: int):
    """Returns a Telethon progress_callback that logs at 25% intervals."""
    last_pct = [0]

    def callback(current: int, total_bytes: int) -> None:
        pct = int(current / total_bytes * 100) if total_bytes else 0
        if pct >= last_pct[0] + 25:
            last_pct[0] = pct - (pct % 25)
            log.info("  Upload '%s': %d%%  (%d / %d bytes)", filename, pct, current, total_bytes)

    return callback
