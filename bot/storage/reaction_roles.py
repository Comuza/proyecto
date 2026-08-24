"""Persistencia de reaction roles (mensajes con roles asignables por reacción/botón)."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass

from bot.storage.base import AtomicJsonStore

logger = logging.getLogger("discord_bot.storage.reaction_roles")


@dataclass(frozen=True, slots=True)
class ReactionRoleEntry:
    emoji: str
    role_id: int
    label: str


@dataclass(frozen=True, slots=True)
class ReactionRoleConfig:
    message_id: int
    channel_id: int
    guild_id: int
    created_by: int
    title: str
    entries: tuple[ReactionRoleEntry, ...] = ()


class ReactionRoleStore(AtomicJsonStore):
    """Almacena configuraciones de reaction roles por servidor."""

    def __init__(self) -> None:
        super().__init__("reaction_roles.json")
        self._configs: dict[str, list[ReactionRoleConfig]] = {}
        self._message_map: dict[int, ReactionRoleConfig] = {}
        self._hydrate()

    def _hydrate(self) -> None:
        for guild_id, configs in self._data.items():
            if not isinstance(configs, list):
                continue
            parsed = []
            for raw in configs:
                if not isinstance(raw, dict):
                    continue
                entries = tuple(
                    ReactionRoleEntry(
                        emoji=e.get("emoji", ""),
                        role_id=e.get("role_id", 0),
                        label=e.get("label", ""),
                    )
                    for e in raw.get("entries", [])
                    if isinstance(e, dict)
                )
                cfg = ReactionRoleConfig(
                    message_id=raw.get("message_id", 0),
                    channel_id=raw.get("channel_id", 0),
                    guild_id=raw.get("guild_id", 0),
                    created_by=raw.get("created_by", 0),
                    title=raw.get("title", ""),
                    entries=entries,
                )
                parsed.append(cfg)
            self._configs[guild_id] = parsed
            for cfg in parsed:
                if cfg.message_id:
                    self._message_map[cfg.message_id] = cfg

    def get_for_message(self, message_id: int) -> ReactionRoleConfig | None:
        return self._message_map.get(message_id)

    def get_all(self, guild_id: int) -> list[ReactionRoleConfig]:
        return list(self._configs.get(str(guild_id), []))

    async def add(
        self,
        guild_id: int,
        message_id: int,
        channel_id: int,
        created_by: int,
        title: str,
        entries: list[ReactionRoleEntry],
    ) -> ReactionRoleConfig:
        async with self._lock:
            key = str(guild_id)
            config = ReactionRoleConfig(
                message_id=message_id,
                channel_id=channel_id,
                guild_id=guild_id,
                created_by=created_by,
                title=title,
                entries=tuple(entries),
            )
            self._configs.setdefault(key, []).append(config)
            self._message_map[message_id] = config
            self._data[key] = [asdict(c) for c in self._configs[key]]
            await self._save()
            return config

    async def remove(self, guild_id: int, message_id: int) -> bool:
        async with self._lock:
            key = str(guild_id)
            configs = self._configs.get(key, [])
            new_configs = [c for c in configs if c.message_id != message_id]
            removed = len(new_configs) < len(configs)
            if removed:
                self._message_map.pop(message_id, None)
                if new_configs:
                    self._configs[key] = new_configs
                    self._data[key] = [asdict(c) for c in new_configs]
                else:
                    self._configs.pop(key, None)
                    self._data.pop(key, None)
                await self._save()
            return removed

    async def remove_all(self, guild_id: int) -> int:
        async with self._lock:
            key = str(guild_id)
            configs = self._configs.pop(key, [])
            for c in configs:
                self._message_map.pop(c.message_id, None)
            self._data.pop(key, None)
            await self._save()
            return len(configs)

    def rebuild_message_map(self) -> None:
        self._message_map.clear()
        for configs in self._configs.values():
            for cfg in configs:
                if cfg.message_id:
                    self._message_map[cfg.message_id] = cfg