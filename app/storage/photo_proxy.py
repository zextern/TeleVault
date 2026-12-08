import re
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from fastapi.responses import Response


async def telegram_photo_response(url: str) -> Response:
    """Read a Telegram preview into request memory and prevent HTTP caching."""
    source = urlsplit(url)
    if source.scheme != "https" or not re.fullmatch(r"cdn[0-9]+\.telesco\.pe", source.netloc):
        raise HTTPException(502, "Unexpected Telegram photo host.")

    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            photo = await client.get(url)
            photo.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(502, "Telegram photo unavailable.") from None

    mime = photo.headers.get("content-type", "").partition(";")[0].lower()
    if mime not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
        raise HTTPException(502, "Unexpected Telegram photo format.")
    return Response(photo.content, media_type=mime, headers={"Cache-Control": "private, no-store"})
