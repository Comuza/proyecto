"""Almacenamiento persistente y aislado de configuración por servidor."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

logger = logging.getLogger("discord_bot.guild_config")

ChannelSetting = Literal["welcome_channel_id", "leave_channel_id", "logs_channel_id"]


@dataclass(frozen=True, slots=True)
class GuildConfig:
    """Canales configurados para un único servidor."""

    welcome_channel_id: int | None = None
    leave_channel_id: int | None = None
    logs_channel_id: int | None = None


class GuildConfigStore:
    """Guarda configuraciones por servidor en un archivo JSON atómico."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or Path("bot/data/guild_config.json")
        self._configs: dict[str, GuildConfig] = {}
        self._lock = asyncio.Lock()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.exception(
                "No se pudo leer la configuración por servidor. "
                "Se iniciará con configuración vacía."
            )
            return

        if not isinstance(raw, dict):
            logger.error("El archivo de configuración por servidor no contiene un objeto JSON.")
            return

        for guild_id, values in raw.items():
            if not isinstance(guild_id, str) or not isinstance(values, dict):
                continue
            self._configs[guild_id] = GuildConfig(
                welcome_channel_id=self._valid_id(values.get("welcome_channel_id")),
                leave_channel_id=self._valid_id(values.get("leave_channel_id")),
                logs_channel_id=self._valid_id(values.get("logs_channel_id")),
            )

    @staticmethod
    def _valid_id(value: object) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int) and value > 0:
            return value
        return None

    def get(self, guild_id: int) -> GuildConfig:
        """Obtiene la configuración sin compartir estado mutable entre servidores."""

        return self._configs.get(str(guild_id), GuildConfig())

    async def set_channel(
        self,
        guild_id: int,
        setting: ChannelSetting,
        channel_id: int,
    ) -> GuildConfig:
        """Actualiza un canal y persiste el conjunto completo de configuraciones."""

        if channel_id <= 0:
            raise ValueError("El ID del canal debe ser positivo.")

        async with self._lock:
            current = self.get(guild_id)
            values = asdict(current)
            values[setting] = channel_id
            updated = GuildConfig(**values)
            self._configs[str(guild_id)] = updated
            await asyncio.to_thread(self._save)
            return updated

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            guild_id: asdict(config)
            for guild_id, config in self._configs.items()
        }

        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = temporary.name
                json.dump(payload, temporary, ensure_ascii=False, indent=2)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, self.path)
        except OSError:
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    logger.exception("No se pudo limpiar el archivo temporal de configuración.")
            raise