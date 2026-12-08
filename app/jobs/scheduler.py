from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select, update

log = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def _update_trending_scores() -> None:
    from app.database import async_session_factory
    from app.models.media import Media

    log.info("Updating trending scores ...")
    now = datetime.now(timezone.utc)

    async with async_session_factory() as db:
        result = await db.execute(
            select(
                Media.id,
                Media.like_count,
                Media.view_count,
                Media.bookmark_count,
                Media.created_at,
            ).where(Media.is_deleted == False)  # noqa: E712
        )
        rows = result.all()

        updated = 0
        for row in rows:
            created_at = row.created_at
            if created_at.tzinfo is None:
                # SQLite returns the stored UTC timestamp without its timezone.
                created_at = created_at.replace(tzinfo=timezone.utc)
            age_hours = max(1.0, (now - created_at).total_seconds() / 3600)
            raw = (row.like_count * 3) + row.view_count + (row.bookmark_count * 2)
            score = round(raw / math.pow(age_hours, 1.2), 4)
            await db.execute(
                update(Media).where(Media.id == row.id).values(trending_score=score)
            )
            updated += 1

        await db.commit()

    log.info("Trending scores updated for %d items.", updated)


async def _reset_api_key_counters() -> None:
    from app.database import async_session_factory
    from app.models.api_key import ApiKey

    log.info("Resetting daily API key counters ...")
    async with async_session_factory() as db:
        await db.execute(
            update(ApiKey)
            .where(ApiKey.is_active == True)  # noqa: E712
            .values(requests_today=0, last_reset=datetime.now(timezone.utc))
        )
        await db.commit()
    log.info("API key counters reset.")


async def _cleanup_soft_deleted() -> None:
    from app.database import async_session_factory
    from app.models.media import Media
    from app.storage.factory import get_storage_provider

    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    log.info("Cleaning up media soft-deleted before %s ...", cutoff.date())

    async with async_session_factory() as db:
        result = await db.execute(
            select(Media).where(
                Media.is_deleted == True,  # noqa: E712
                Media.deleted_at < cutoff,
            )
        )
        stale = result.scalars().all()

        storage = get_storage_provider()
        for m in stale:
            try:
                await storage.delete_file(m.telegram_message_id, m.telegram_channel_id)
            except Exception as exc:
                log.warning("Could not delete Telegram msg %d: %s", m.telegram_message_id, exc)
            await db.delete(m)

        await db.commit()

    log.info("Cleaned up %d stale media records.", len(stale))


async def _sync_public_channels() -> None:
    from app.routers.channels import sync_all_active_channels

    try:
        result = await sync_all_active_channels(limit_per_channel=120)
        log.info("Public channel sync completed: %s", result)
    except Exception as exc:
        log.warning("Scheduled public channel sync failed: %s", exc)


def start_scheduler() -> None:
    scheduler.add_job(_update_trending_scores, "interval", hours=1, id="trending_scores", replace_existing=True)
    scheduler.add_job(_sync_public_channels, "interval", minutes=30, id="sync_public_channels", replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(
        _cleanup_soft_deleted,
        "cron",
        hour=0,
        minute=0,
        id="cleanup_deleted",
        replace_existing=True,
    )
    scheduler.add_job(
        _reset_api_key_counters,
        "cron",
        hour=0,
        minute=0,
        id="reset_api_keys",
        replace_existing=True,
    )
    scheduler.start()
    log.info("APScheduler started.")


def stop_scheduler() -> None:
    scheduler.shutdown(wait=False)
    log.info("APScheduler stopped.")
