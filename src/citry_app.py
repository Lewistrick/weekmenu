"""The Citry instance shared by every Citry component.

Litestar remains the application host. Citry only serves component assets and
event routes, mounted below ``/_citry``. Components register themselves on this
instance when their module is imported.
"""

import os
from collections.abc import Awaitable, Callable
from typing import Any

from citry import Citry
from citry.contrib.asgi import asgi_app

from src.url_path import path_with_base

CITRY_MOUNT_PATH = "/_citry"
CITRY_SECRET = os.environ.get("CITRY_SECRET") or os.environ.get(
    "SESSION_SECRET",
    "weekmenu-session-secret-key-32b!",
)

citry = Citry(secret=CITRY_SECRET)
citry.set_mounted_prefix(path_with_base(CITRY_MOUNT_PATH))


def create_citry_asgi_app() -> Callable[
    [dict[str, Any], Callable, Callable], Awaitable[None]
]:
    """Build the ASGI app serving Citry, mountable from Litestar.

    Litestar mounts a raw ASGI app at its route path, strips that prefix from
    ``scope["path"]``, and forces a trailing slash on the remainder. Citry's
    ASGI adapter instead expects the full path with the mount prefix in
    ``root_path`` and no trailing slash, so restore that shape before dispatch.
    """
    inner = asgi_app(citry)
    mount_prefix = path_with_base(CITRY_MOUNT_PATH)

    async def app(scope: dict[str, Any], receive: Callable, send: Callable) -> None:
        if scope["type"] == "http":
            scope = dict(scope)
            remaining = scope["path"]
            if remaining != "/" and remaining.endswith("/"):
                remaining = remaining[:-1]
            scope["path"] = mount_prefix + remaining
            scope["root_path"] = mount_prefix
        await inner(scope, receive, send)

    return app
