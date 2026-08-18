"""Comando slash de resumen del estado de configuración por servidor."""

from __future__ import annotations

import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from bot.storage.guild_config import GuildConfig, GuildConfigStore, SystemSetting
from bot.utils.embeds import ERROR_COLOR, PRIMARY_COLOR, build_embed

logger = logging.getLogger("discord_bot.cogs.setup")

SYSTEM_LABELS: dict[SystemSetting, str] = {
    "welcome": "Bienvenida",
    "leave": "Despedida",
    "logs": "Registros",
}


class Setup(commands.Cog):
    """Muestra el estado real de los sistemas configurables del servidor."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store: GuildConfigStore = bot.guild_config

    def _footer_name(self) -> str:
        return self.bot.user.name if self.bot.user is not None else "Bot de Discord"

    def _embed(
        self,
        title: str,
        description: str,
        *,
        color: discord.Colour = PRIMARY_COLOR,
    ) -> discord.Embed:
        return build_embed(title, description, color=color, footer=self._footer_name())

    async def _send_error(
        self,
        interaction: discord.Interaction[Any],
        description: str,
    ) -> None:
        embed = self._embed(
            "No se pudo consultar la configuración",
            description,
            color=ERROR_COLOR,
        )
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            logger.exception("No se pudo enviar el error privado de /setup.")

    def _channel_status(
        self,
        guild: discord.Guild,
        config: GuildConfig,
        system: SystemSetting,
    ) -> str:
        channel_id = getattr(config, f"{system}_channel_id")
        enabled = getattr(config, f"{system}_enabled")

        if not enabled:
            return "⚪ Desactivado"
        if channel_id is None:
            return "⚪ No configurado"

        channel = guild.get_channel(channel_id)
        if channel is None:
            return f"⚠️ Canal no disponible (`{channel_id}`)"
        if getattr(channel, "guild", None) is not None and channel.guild.id != guild.id:
            return f"⚠️ Configuración inválida (`{channel_id}`)"
        return f"✅ Activo — {channel.mention}"

    def _mute_role_status(self, guild: discord.Guild, config: GuildConfig) -> str:
        if config.mute_role_id is None:
            return "⚪ No configurado"
        role = guild.get_role(config.mute_role_id)
        if role is None:
            return f"⚠️ Rol no disponible (`{config.mute_role_id}`)"
        return f"✅ Configurado — {role.mention}"

    def _loaded_modules(self) -> str:
        """Solo informa qué módulos están cargados, no su estado configurado."""
        modules = [cog.__cog_name__ for cog in self.bot.cogs.values()]
        return "\n".join(f"• {name}" for name in sorted(modules)) or "⚪ Ningún módulo cargado"

    def _configuration_fields(
        self,
        guild: discord.Guild,
        config: GuildConfig,
    ) -> list[tuple[str, str]]:
        fields = []
        for system, label in SYSTEM_LABELS.items():
            fields.append((f"Sistema {label}", self._channel_status(guild, config, system)))
        fields.append(("Rol de mute", self._mute_role_status(guild, config)))
        return fields

    @app_commands.command(
        name="setup",
        description="Muestra el estado general de configuración del servidor.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def setup(self, interaction: discord.Interaction[Any]) -> None:
        """Muestra un resumen privado para administradores."""

        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return

        try:
            config = self.store.get(guild.id)
            embed = self._embed(
                "Configuración general del servidor",
                f"Resumen actual de **{guild.name}**.\n\n"
                "**Sistemas activos y canales**\n"
                "Se configura con `/welcome`, `/leave`, `/logs` y el grupo `/config`.",
            )
            for name, value in self._configuration_fields(guild, config):
                embed.add_field(name=name, value=value[:1024], inline=False)
            embed.add_field(
                name="Módulos cargados",
                value=(
                    "Solo informativo: un módulo cargado no significa que el "
                    "sistema esté activo o configurado.\n\n"
                    f"{self._loaded_modules()}"
                ),
                inline=False,
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
        except (discord.HTTPException, ValueError):
            logger.exception("No se pudo ejecutar /setup en el servidor %s.", guild.id)
            await self._send_error(
                interaction,
                "No se pudo obtener el estado actual. Inténtalo nuevamente.",
            )
        except Exception:
            logger.exception("Error inesperado al ejecutar /setup en el servidor %s.", guild.id)
            await self._send_error(
                interaction,
                "Ocurrió un error inesperado. El equipo ya fue notificado.",
            )


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(Setup(bot))