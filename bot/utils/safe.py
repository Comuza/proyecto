"""Decoradores y utilidades seguras para listeners de Discord."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from functools import wraps

logger = logging.getLogger("discord_bot.utils.safe")


def safe_listener[**P, R](
    function: Callable[..., Awaitable[R]],
) -> Callable[..., Awaitable[R | None]]:
    """Evita que un fallo de un evento cierre o interrumpa el bot."""

    @wraps(function)
    async def wrapped(*args: P.args, **kwargs: P.kwargs) -> R | None:
        try:
            return await function(*args, **kwargs)
        except Exception:
            logger.exception("Error no controlado en el evento %s.", function.__name__)
            return None

    return wrapped