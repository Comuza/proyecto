"""Logging compatible con Replit, Render y otros hostings."""

from __future__ import annotations

import logging
import sys


def configure_logging(level_name: str) -> logging.Logger:
    """Configura logs en stdout para que el hosting pueda capturarlos."""

    level = getattr(logging, level_name.upper(), None)
    if not isinstance(level, int):
        level = logging.INFO

    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
    return logging.getLogger("discord_bot")