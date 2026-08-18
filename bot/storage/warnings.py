"""Advertencias persistentes por servidor y usuario."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from bot.storage.base import AtomicJsonStore

logger = logging.getLogger("discord_bot.storage.warnings")

_RECORD_KEYS = ("guild_id", "user_id", "moderator_id", "reason", "created_at")


@dataclass(frozen=True, slots=True)
class WarningRecord:
    """Una advertencia registrada contra un usuario de un servidor."""

    guild_id: int
    user_id: int
    moderator_id: int
    reason: str
    created_at: str


class WarningsStore(AtomicJsonStore):
    """Almacén de warnings aislado por guild_id y user_id.

    Estructura: ``{guild_id: {user_id: [WarningRecord, ...]}}``.
    Ninguna consulta cruza guilds: siempre se filtra por guild_id.
    """

    def __init__(self) -> None:
        super().__init__("warnings.json")

    async def add(
        self,
        guild_id: int,
        user_id: int,
        moderator_id: int,
        reason: str,
    ) -> WarningRecord:
        async with self._lock:
            record = WarningRecord(
                guild_id=guild_id,
                user_id=user_id,
                moderator_id=moderator_id,
                reason=reason.strip() or "Sin motivo indicado",
                created_at=datetime.now(UTC).isoformat(timespec="seconds"),
            )
            guild = self._data.get(str(guild_id))
            if not isinstance(guild, dict):
                guild = {}
                self._data[str(guild_id)] = guild
            records = guild.get(str(user_id))
            if not isinstance(records, list):
                records = []
                guild[str(user_id)] = records
            records.append(asdict(record))
            await self._save()
            return record

    def list_for(self, guild_id: int, user_id: int) -> list[WarningRecord]:
        guild = self._data.get(str(guild_id))
        if not isinstance(guild, dict):
            return []
        records = guild.get(str(user_id))
        if not isinstance(records, list):
            return []
        parsed: list[WarningRecord] = []
        for item in records:
            if not isinstance(item, dict):
                continue
            parsed.append(
                WarningRecord(
                    guild_id=item.get("guild_id") or 0,
                    user_id=item.get("user_id") or 0,
                    moderator_id=item.get("moderator_id") or 0,
                    reason=str(item.get("reason", "")),
                    created_at=str(item.get("created_at", "")),
                )
            )
        return parsed

    async def clear(self, guild_id: int, user_id: int) -> int:
        """Elimina los warnings de un usuario. Devuelve cuántos se borraron."""
        async with self._lock:
            guild = self._data.get(str(guild_id))
            if not isinstance(guild, dict):
                return 0
            records = guild.get(str(user_id))
            if not isinstance(records, list):
                return 0
            count = len(records)
            del guild[str(user_id)]
            await self._save()
            return count