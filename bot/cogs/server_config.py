"""Comandos slash para configurar Welcome, Leave y Logs por servidor."""

from __future__ import annotations

import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from bot.guild_config import ChannelSetting, GuildConfigStore

logger = logging.getLogger("discord_bot.cogs.server_config")

PRIMARY_COLOR = discord.Colour.from_rgb(88, 101, 242)
SUCCESS_COLOR = discord.Colour.from_rgb(46, 204, 113)
ERROR_COLOR = discord.Colour.from_rgb(231, 76, 60)


class ServerConfig(commands.Cog):
    """Permite a cada administrador configurar sus propios canales."""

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
        embed = discord.Embed(
            title=title,
            description=description,
            colour=color,
            timestamp=discord.utils.utcnow(),
        )
        embed.set_footer(text=self._footer_name())
        return embed

    async def _send_error(
        self,
        interaction: discord.Interaction[Any],
        description: str,
    ) -> None:
        embed = self._embed("No se pudo guardar la configuración", description, color=ERROR_COLOR)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            logger.exception("No se pudo enviar el error privado de configuración.")

    async def _save_channel(
        self,
        interaction: discord.Interaction[Any],
        channel: discord.TextChannel,
        setting: ChannelSetting,
        label: str,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return

        bot_member = guild.me
        if bot_member is None:
            await self._send_error(
                interaction,
                "No pude verificar los permisos del bot en este servidor.",
            )
            return

        permissions = channel.permissions_for(bot_member)
        if not permissions.view_channel or not permissions.send_messages or not permissions.embed_links:
            await self._send_error(
                interaction,
                f"No puedo enviar embeds en {channel.mention}. "
                "Concede `Ver canal`, `Enviar mensajes` y `Insertar enlaces`.",
            )
            return

        try:
            await self.store.set_channel(guild.id, setting, channel.id)
            await interaction.response.send_message(
                embed=self._embed(
                    f"Canal de {label} configurado",
                    f"Los mensajes de **{label.lower()}** de este servidor se enviarán en "
                    f"{channel.mention}.\n\nLa configuración quedó guardada de forma permanente.",
                    color=SUCCESS_COLOR,
                )
            )
        except (OSError, ValueError, discord.HTTPException):
            logger.exception(
                "No se pudo guardar el canal de %s para el servidor %s.",
                label,
                guild.id,
            )
            await self._send_error(
                interaction,
                "No se pudo guardar la configuración. Inténtalo nuevamente.",
            )
        except Exception:
            logger.exception(
                "Error inesperado al configurar %s en el servidor %s.",
                label,
                guild.id,
            )
            await self._send_error(
                interaction,
                "Ocurrió un error inesperado. El equipo ya fue notificado.",
            )

    @app_commands.command(
        name="welcome",
        description="Configura el canal de mensajes de bienvenida.",
    )
    @app_commands.describe(channel="Canal donde se enviarán las bienvenidas.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def welcome(
        self,
        interaction: discord.Interaction[Any],
        channel: discord.TextChannel,
    ) -> None:
        await self._save_channel(interaction, channel, "welcome_channel_id", "bienvenida")

    @app_commands.command(
        name="leave",
        description="Configura el canal de mensajes de despedida.",
    )
    @app_commands.describe(channel="Canal donde se enviarán las despedidas.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def leave(
        self,
        interaction: discord.Interaction[Any],
        channel: discord.TextChannel,
    ) -> None:
        await self._save_channel(interaction, channel, "leave_channel_id", "despedida")

    @app_commands.command(
        name="logs",
        description="Configura el canal de registros del servidor.",
    )
    @app_commands.describe(channel="Canal donde se enviarán los registros.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def logs(
        self,
        interaction: discord.Interaction[Any],
        channel: discord.TextChannel,
    ) -> None:
        await self._save_channel(interaction, channel, "logs_channel_id", "logs")


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(ServerConfig(bot))