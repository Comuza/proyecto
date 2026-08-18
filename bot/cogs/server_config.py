"""Comandos slash para configurar Welcome, Leave y Logs por servidor."""

from __future__ import annotations

import logging
from typing import Any, Literal

import discord
from discord import app_commands
from discord.ext import commands

from bot.storage.guild_config import ChannelSetting, GuildConfigStore, SystemSetting
from bot.utils.embeds import (
    ERROR_COLOR,
    PRIMARY_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
    build_embed,
)

logger = logging.getLogger("discord_bot.cogs.server_config")

SYSTEMS: dict[SystemSetting, tuple[str, str]] = {
    "welcome": ("welcome_channel_id", "Bienvenida"),
    "leave": ("leave_channel_id", "Despedida"),
    "logs": ("logs_channel_id", "Logs"),
}

MAX_MESSAGE_LENGTH = 3500


class ServerConfig(commands.Cog):
    """Permite a cada administrador configurar los sistemas de su servidor."""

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

    config = app_commands.Group(
        name="config",
        description="Configura los sistemas del bot en este servidor.",
    )

    @config.command(
        name="system",
        description="Activa o desactiva un sistema del bot.",
    )
    @app_commands.describe(
        system="Sistema que quieres activar o desactivar.",
        enabled="True para activar, False para desactivar.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def config_system(
        self,
        interaction: discord.Interaction[Any],
        system: Literal["welcome", "leave", "logs"],
        enabled: bool,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return

        channel_field, label = SYSTEMS[system]
        try:
            updated = await self.store.update(
                guild.id,
                **{f"{system}_enabled": enabled},
            )
            channel_id = getattr(updated, channel_field)
            state = "activado" if enabled else "desactivado"
            detail = (
                f"El sistema **{label}** quedó **{state}**."
                if not enabled or channel_id is not None
                else f"El sistema **{label}** quedó activado, pero aún no tiene canal "
                "configurado. Configúralo con `/welcome`, `/leave` o `/logs`."
            )
            await interaction.response.send_message(
                embed=self._embed(
                    f"Sistema {state}",
                    detail,
                    color=SUCCESS_COLOR if enabled else WARNING_COLOR,
                )
            )
        except (OSError, ValueError, discord.HTTPException):
            logger.exception(
                "No se pudo cambiar el estado de %s en el servidor %s.",
                system,
                guild.id,
            )
            await self._send_error(
                interaction,
                "No se pudo guardar el cambio. Inténtalo nuevamente.",
            )

    @config.command(
        name="mute_role",
        description="Configura el rol que usa el bot para silenciar usuarios.",
    )
    @app_commands.describe(role="Rol de mute. Debe estar por debajo del rol más alto del bot.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def config_mute_role(
        self,
        interaction: discord.Interaction[Any],
        role: discord.Role,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return
        if role == guild.default_role:
            await self._send_error(
                interaction,
                "El rol @everyone no puede usarse como rol de mute.",
            )
            return
        bot_member = guild.me
        if bot_member is None or role >= bot_member.top_role:
            await self._send_error(
                interaction,
                "El rol de mute debe estar por debajo del rol más alto del bot.",
            )
            return
        if not bot_member.guild_permissions.manage_roles:
            await self._send_error(
                interaction,
                "Necesito el permiso `Gestionar roles` para poder aplicar el mute.",
            )
            return

        try:
            await self.store.update(guild.id, mute_role_id=role.id)
            await interaction.response.send_message(
                embed=self._embed(
                    "Rol de mute configurado",
                    f"El rol **{role.mention}** se usará para `/mute` y `/unmute` "
                    "en este servidor.",
                    color=SUCCESS_COLOR,
                )
            )
        except (OSError, ValueError, discord.HTTPException):
            logger.exception(
                "No se pudo guardar el rol mute del servidor %s.",
                guild.id,
            )
            await self._send_error(
                interaction,
                "No se pudo guardar la configuración. Inténtalo nuevamente.",
            )

    async def _save_message(
        self,
        interaction: discord.Interaction[Any],
        *,
        field: Literal["welcome_message", "leave_message"],
        label: str,
        text: str,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return

        cleaned = text.strip()
        if cleaned.lower() == "off":
            cleaned = ""
        if cleaned and len(cleaned) > MAX_MESSAGE_LENGTH:
            await self._send_error(
                interaction,
                f"El mensaje no puede superar los {MAX_MESSAGE_LENGTH} caracteres.",
            )
            return

        try:
            await self.store.update(guild.id, **{field: cleaned or None})
            if not cleaned:
                await interaction.response.send_message(
                    embed=self._embed(
                        f"Mensaje de {label} restablecido",
                        "Se usará el mensaje por defecto del bot.",
                        color=SUCCESS_COLOR,
                    )
                )
                return
            await interaction.response.send_message(
                embed=self._embed(
                    f"Mensaje de {label} guardado",
                    "Variables disponibles: `{user}`, `{username}`, `{server}`, "
                    "`{memberCount}`.\n\n"
                    f"**Texto guardado:**\n{cleaned}",
                    color=SUCCESS_COLOR,
                )
            )
        except (OSError, ValueError, discord.HTTPException):
            logger.exception(
                "No se pudo guardar el mensaje de %s del servidor %s.",
                label,
                guild.id,
            )
            await self._send_error(
                interaction,
                "No se pudo guardar el mensaje. Inténtalo nuevamente.",
            )

    @config.command(
        name="welcome_message",
        description="Personaliza el mensaje de bienvenida. Usa 'off' para el texto por defecto.",
    )
    @app_commands.describe(
        text="Texto del mensaje. Variables: {user} {username} {server} {memberCount}."
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def config_welcome_message(
        self,
        interaction: discord.Interaction[Any],
        text: str,
    ) -> None:
        await self._save_message(interaction, field="welcome_message", label="bienvenida", text=text)

    @config.command(
        name="leave_message",
        description="Personaliza el mensaje de despedida. Usa 'off' para el texto por defecto.",
    )
    @app_commands.describe(
        text="Texto del mensaje. Variables: {user} {username} {server} {memberCount}."
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def config_leave_message(
        self,
        interaction: discord.Interaction[Any],
        text: str,
    ) -> None:
        await self._save_message(interaction, field="leave_message", label="despedida", text=text)

    @config.command(
        name="clear_channel",
        description="Elimina el canal de un sistema y lo desactiva.",
    )
    @app_commands.describe(system="Sistema cuyo canal quieres eliminar.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def config_clear_channel(
        self,
        interaction: discord.Interaction[Any],
        system: Literal["welcome", "leave", "logs"],
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return

        setting: ChannelSetting = f"{system}_channel_id"  # type: ignore[assignment]
        _, label = SYSTEMS[system]
        try:
            await self.store.clear_channel(guild.id, setting)
            await interaction.response.send_message(
                embed=self._embed(
                    "Canal eliminado",
                    f"Se eliminó el canal de **{label}** y el sistema quedó desactivado.",
                    color=SUCCESS_COLOR,
                )
            )
        except (OSError, ValueError, discord.HTTPException):
            logger.exception(
                "No se pudo eliminar el canal de %s del servidor %s.",
                system,
                guild.id,
            )
            await self._send_error(
                interaction,
                "No se pudo guardar el cambio. Inténtalo nuevamente.",
            )


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(ServerConfig(bot))