"""Configuración persistente y aislada por servidor."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Literal

from bot.storage.base import AtomicJsonStore

logger = logging.getLogger("discord_bot.storage.guild_config")

ChannelSetting = Literal["welcome_channel_id", "leave_channel_id", "logs_channel_id"]
SystemSetting = Literal["welcome", "leave", "logs"]

_SYSTEM_FIELDS: dict[SystemSetting, tuple[str, str]] = {
    "welcome": ("welcome_channel_id", "welcome_enabled"),
    "leave": ("leave_channel_id", "leave_enabled"),
    "logs": ("logs_channel_id", "logs_enabled"),
}


@dataclass(frozen=True, slots=True)
class GuildConfig:
    """Configuración de los sistemas del bot para un único servidor."""

    welcome_channel_id: int | None = None
    welcome_enabled: bool = True
    welcome_message: str | None = None
    leave_channel_id: int | None = None
    leave_enabled: bool = True
    leave_message: str | None = None
    logs_channel_id: int | None = None
    logs_enabled: bool = True
    mute_role_id: int | None = None
    automod_enabled: bool = False
    automod_banned_words: tuple[str, ...] = ()
    automod_spam_threshold: int = 5
    automod_spam_window: int = 10
    automod_max_mentions: int = 5
    automod_block_links: bool = False
    anti_raid_enabled: bool = False
    anti_raid_join_threshold: int = 10
    anti_raid_window: int = 30
    anti_raid_action: str = "none"
    autorole_enabled: bool = False
    autorole_role_id: int | None = None
    invites_enabled: bool = False
    invites_mode: str = "log"
    invites_whitelist: tuple[str, ...] = ()

    def system_active(self, system: SystemSetting) -> bool:
        """Un sistema está activo si tiene canal configurado y está habilitado."""
        channel_field, enabled_field = _SYSTEM_FIELDS[system]
        return bool(getattr(self, channel_field)) and bool(getattr(self, enabled_field))


class GuildConfigStore(AtomicJsonStore):
    """Configuraciones por servidor, aisladas por guild_id.

    La clave del JSON es el guild_id (str). Un servidor nunca puede leer ni
    modificar la configuración de otro porque siempre se accede por su propio
    guild_id y cada guild guarda su copia completa del modelo.
    """

    def __init__(self) -> None:
        super().__init__("guild_config.json")
        self._configs: dict[str, GuildConfig] = {}
        self._hydrate()

    def _hydrate(self) -> None:
        for guild_id, values in self._data.items():
            if not isinstance(guild_id, str) or not isinstance(values, dict):
                logger.warning(
                    "Entrada inválida en la configuración por servidor: %r",
                    guild_id,
                )
                continue
            self._configs[guild_id] = self._from_dict(values)

    @staticmethod
    def _valid_id(value: object) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int) and value > 0:
            return value
        return None

    @staticmethod
    def _valid_str(value: object) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned if cleaned else None
        return None

    @staticmethod
    def _valid_bool(value: object, default: bool = True) -> bool:
        return value if isinstance(value, bool) else default

    @classmethod
    def _from_dict(cls, values: dict) -> GuildConfig:
        return GuildConfig(
            welcome_channel_id=cls._valid_id(values.get("welcome_channel_id")),
            welcome_enabled=cls._valid_bool(values.get("welcome_enabled")),
            welcome_message=cls._valid_str(values.get("welcome_message")),
            leave_channel_id=cls._valid_id(values.get("leave_channel_id")),
            leave_enabled=cls._valid_bool(values.get("leave_enabled")),
            leave_message=cls._valid_str(values.get("leave_message")),
            logs_channel_id=cls._valid_id(values.get("logs_channel_id")),
            logs_enabled=cls._valid_bool(values.get("logs_enabled")),
            mute_role_id=cls._valid_id(values.get("mute_role_id")),
            automod_enabled=cls._valid_bool(values.get("automod_enabled"), False),
            automod_banned_words=cls._valid_word_list(values.get("automod_banned_words")),
            automod_spam_threshold=cls._valid_positive_int(values.get("automod_spam_threshold"), 5),
            automod_spam_window=cls._valid_positive_int(values.get("automod_spam_window"), 10),
            automod_max_mentions=cls._valid_positive_int(values.get("automod_max_mentions"), 5),
            automod_block_links=cls._valid_bool(values.get("automod_block_links"), False),
            anti_raid_enabled=cls._valid_bool(values.get("anti_raid_enabled"), False),
            anti_raid_join_threshold=cls._valid_positive_int(
                values.get("anti_raid_join_threshold"), 10
            ),
            anti_raid_window=cls._valid_positive_int(values.get("anti_raid_window"), 30),
            anti_raid_action=cls._valid_action(values.get("anti_raid_action")),
            autorole_enabled=cls._valid_bool(values.get("autorole_enabled"), False),
            autorole_role_id=cls._valid_id(values.get("autorole_role_id")),
            invites_enabled=cls._valid_bool(values.get("invites_enabled"), False),
            invites_mode=cls._valid_invite_mode(values.get("invites_mode")),
            invites_whitelist=cls._valid_word_list(values.get("invites_whitelist")),
        )

    @staticmethod
    def _valid_word_list(value: object) -> tuple[str, ...]:
        if not isinstance(value, (list, tuple)):
            return ()
        return tuple(
            str(word).strip().lower()
            for word in value
            if isinstance(word, str) and word.strip()
        )

    @staticmethod
    def _valid_positive_int(value: object, default: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return default
        return value

    @staticmethod
    def _valid_action(value: object) -> str:
        if value in ("none", "kick", "timeout"):
            return value
        return "none"

    @staticmethod
    def _valid_invite_mode(value: object) -> str:
        if value in ("log", "block", "whitelist"):
            return value
        return "log"

    @classmethod
    def _coerce(cls, key: str, value: object) -> object:
        """Normaliza un valor de configuración por campo conocido."""
        if key == "mute_role_id" or key.endswith("_channel_id"):
            coerced = cls._valid_id(value)
            if value is not None and coerced is None:
                raise ValueError(f"El campo {key} debe ser un ID numérico positivo.")
            return coerced
        if key.endswith("_enabled") or key == "automod_block_links":
            if not isinstance(value, bool):
                raise ValueError(f"El campo {key} debe ser verdadero o falso.")
            return value
        if key.endswith("_message"):
            return cls._valid_str(value)
        if key == "automod_banned_words":
            if not isinstance(value, (list, tuple)):
                raise ValueError(
                    "Las palabras prohibidas deben indicarse como una lista."
                )
            return tuple(
                str(word).strip().lower()
                for word in value
                if isinstance(word, str) and word.strip()
            )
        if key in {
            "automod_spam_threshold",
            "automod_spam_window",
            "automod_max_mentions",
            "anti_raid_join_threshold",
            "anti_raid_window",
        }:
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"El campo {key} debe ser un número entero positivo.")
            return value
        if key == "anti_raid_action":
            if value not in ("none", "kick", "timeout"):
                raise ValueError("La acción anti-raid debe ser none, kick o timeout.")
            return value
        if key == "autorole_role_id":
            coerced = cls._valid_id(value)
            if value is not None and coerced is None:
                raise ValueError("El campo autorole_role_id debe ser un ID numérico positivo.")
            return coerced
        if key == "autorole_enabled":
            if not isinstance(value, bool):
                raise ValueError("El campo autorole_enabled debe ser verdadero o falso.")
            return value
        if key == "invites_enabled":
            if not isinstance(value, bool):
                raise ValueError("El campo invites_enabled debe ser verdadero o falso.")
            return value
        if key == "invites_mode":
            if value not in ("log", "block", "whitelist"):
                raise ValueError("El modo de invitaciones debe ser log, block o whitelist.")
            return value
        if key == "invites_whitelist":
            if not isinstance(value, (list, tuple)):
                raise ValueError("La whitelist debe indicarse como una lista.")
            return tuple(
                str(code).strip().lower()
                for code in value
                if isinstance(code, str) and code.strip()
            )
        raise ValueError(f"Campo de configuración desconocido: {key}")

    def get(self, guild_id: int) -> GuildConfig:
        """Devuelve una copia inmutable; nunca comparte estado entre servidores."""
        return self._configs.get(str(guild_id), GuildConfig())

    async def update(self, guild_id: int, **changes: object) -> GuildConfig:
        """Aplica y persiste cambios validados, devolviendo la configuración nueva."""
        async with self._lock:
            current = self.get(guild_id)
            values = asdict(current)
            for key, value in changes.items():
                values[key] = self._coerce(key, value)
            updated = GuildConfig(**values)
            self._persist(guild_id, updated)
            await self._save()
            return updated

    async def set_channel(
        self,
        guild_id: int,
        setting: ChannelSetting,
        channel_id: int,
    ) -> GuildConfig:
        """Configura un canal y habilita el sistema correspondiente."""
        system = setting.split("_")[0]
        return await self.update(
            guild_id,
            **{setting: channel_id, f"{system}_enabled": True},
        )

    async def clear_channel(
        self,
        guild_id: int,
        setting: ChannelSetting,
    ) -> GuildConfig:
        """Elimina el canal de un sistema y lo desactiva."""
        system = setting.split("_")[0]
        return await self.update(
            guild_id,
            **{setting: None, f"{system}_enabled": False},
        )

    def _persist(self, guild_id: int, updated: GuildConfig) -> None:
        key = str(guild_id)
        self._configs[key] = updated
        self._data[key] = asdict(updated)