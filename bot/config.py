"""Configuración centralizada y validada desde variables de entorno.

Solo contiene configuración de proceso. Los canales, roles y estados de los
sistemas viven por servidor en ``bot.storage.guild_config`` y nunca aquí.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigurationError(RuntimeError):
    """Se lanza cuando falta una configuración obligatoria."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Configuración inmutable del proceso del bot."""

    discord_token: str
    discord_guild_id: int | None
    log_level: str
    reconnect_initial_delay: float = 5.0
    reconnect_max_delay: float = 60.0

    @classmethod
    def from_environment(cls) -> Settings:
        token = os.getenv("DISCORD_TOKEN", "").strip()
        if not token:
            raise ConfigurationError(
                "Falta la variable de entorno obligatoria DISCORD_TOKEN."
            )

        guild_id = _read_optional_positive_int("DISCORD_GUILD_ID")
        log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO"
        return cls(
            discord_token=token,
            discord_guild_id=guild_id,
            log_level=log_level,
            reconnect_initial_delay=_read_positive_float(
                "RECONNECT_INITIAL_DELAY",
                cls.reconnect_initial_delay,
            ),
            reconnect_max_delay=_read_positive_float(
                "RECONNECT_MAX_DELAY",
                cls.reconnect_max_delay,
            ),
        )


def _read_optional_positive_int(name: str) -> int | None:
    value = os.getenv(name, "").strip()
    if not value:
        return None

    try:
        parsed = int(value)
    except ValueError as error:
        raise ConfigurationError(
            f"La variable {name} debe ser un número entero positivo."
        ) from error

    if parsed <= 0:
        raise ConfigurationError(
            f"La variable {name} debe ser un número entero positivo."
        )
    return parsed


def _read_positive_float(name: str, default: float) -> float:
    value = os.getenv(name, "").strip()
    if not value:
        return default

    try:
        parsed = float(value)
    except ValueError as error:
        raise ConfigurationError(
            f"La variable {name} debe ser un número positivo."
        ) from error

    if parsed <= 0:
        raise ConfigurationError(
            f"La variable {name} debe ser un número positivo."
        )
    return parsed