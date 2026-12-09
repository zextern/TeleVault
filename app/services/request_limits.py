from anyio import CapacityLimiter, WouldBlock
from starlette._utils import get_route_path
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class UploadConcurrencyLimit:
    def __init__(self, app: ASGIApp):
        self.app = app
        self.slots = CapacityLimiter(4)

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or get_route_path(scope).rstrip("/") not in {"/api/media/upload", "/api/v1/upload"}):
            return await self.app(scope, receive, send)
        try:
            self.slots.acquire_nowait()
        except WouldBlock:
            return await JSONResponse({"detail": "Uploads busy. Try again shortly."}, 429)(scope, receive, send)
        try:
            return await self.app(scope, receive, send)
        finally:
            self.slots.release()
