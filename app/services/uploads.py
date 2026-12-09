import io
import mimetypes

from fastapi import HTTPException, UploadFile
from PIL import Image

from app.config import get_settings
from app.models.media import FileType

MAX_PREVIEW_PIXELS = 24_000_000

_MIME_TO_FILE_TYPE: dict[str, FileType] = {
    "image/jpeg": FileType.image,
    "image/png": FileType.image,
    "image/webp": FileType.image,
    "image/bmp": FileType.image,
    "image/gif": FileType.gif,
    "video/mp4": FileType.video,
    "video/mpeg": FileType.video,
    "video/quicktime": FileType.video,
    "video/x-msvideo": FileType.video,
    "video/webm": FileType.video,
    "video/x-matroska": FileType.video,
    "audio/mpeg": FileType.audio,
    "audio/ogg": FileType.audio,
    "audio/wav": FileType.audio,
    "application/pdf": FileType.pdf,
    "application/zip": FileType.zip,
    "application/x-zip-compressed": FileType.zip,
    "application/msword": FileType.document,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": FileType.document,
}


SAFE_INLINE_MIMES: frozenset[str] = frozenset({
    "image/jpeg", "image/png", "image/webp", "image/bmp", "image/gif",
    "video/mp4", "video/webm", "audio/mpeg", "audio/ogg", "audio/wav",
})
_BLOCKED_UPLOAD_MIMES: frozenset[str] = frozenset({
    "image/svg+xml", "text/html", "application/xhtml+xml",
    "application/javascript", "text/javascript",
})


def _infer_file_type(mime: str | None, filename: str) -> FileType:
    if mime and mime in _MIME_TO_FILE_TYPE:
        return _MIME_TO_FILE_TYPE[mime]
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    mapping = {
        "jpg": FileType.image, "jpeg": FileType.image, "png": FileType.image,
        "webp": FileType.image, "bmp": FileType.image,
        "gif": FileType.gif,
        "mp4": FileType.video, "avi": FileType.video, "mkv": FileType.video,
        "mov": FileType.video, "webm": FileType.video,
        "mp3": FileType.audio, "wav": FileType.audio, "ogg": FileType.audio,
        "pdf": FileType.pdf,
        "zip": FileType.zip, "rar": FileType.zip, "7z": FileType.zip,
        "doc": FileType.document, "docx": FileType.document, "txt": FileType.document,
    }
    return mapping.get(ext, FileType.other)


async def read_upload(file: UploadFile) -> tuple[bytes, str, FileType]:
    filename = file.filename or "upload"
    guessed = mimetypes.guess_type(filename)[0]
    mime = (file.content_type or guessed or "application/octet-stream").partition(";")[0].strip().lower()
    if mime in _BLOCKED_UPLOAD_MIMES or guessed in _BLOCKED_UPLOAD_MIMES:
        raise HTTPException(415, "Unsupported or unsafe file type.")

    limit = get_settings().max_upload_bytes
    data = io.BytesIO()
    while chunk := await file.read(min(1024 * 1024, limit - data.tell() + 1)):
        if data.tell() + len(chunk) > limit:
            raise HTTPException(413, "Upload exceeds the configured size limit.")
        data.write(chunk)

    file_type = _infer_file_type(mime, filename)
    if file_type in (FileType.image, FileType.gif) or mime.startswith("image/"):
        data.seek(0)
        try:
            with Image.open(data, formats=("JPEG", "PNG", "GIF", "WEBP", "BMP")) as image:
                if image.width * image.height > MAX_PREVIEW_PIXELS:
                    raise HTTPException(415, "Image dimensions are too large.")
                mime = Image.MIME[image.format]
                image.verify()
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise HTTPException(415, "Invalid or unsupported image.") from exc
        file_type = _MIME_TO_FILE_TYPE[mime]
    return data.getvalue(), mime, file_type
