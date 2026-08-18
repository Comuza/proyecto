"""Servicio compartido para publicar logs de servidor en el canal configurado."""

from __future__ import annotations

import logging
from typing import Any

import discord

from bot.utils.embeds import INFO_COLOR, build_embed

logger = logging.getLogger("discord_bot.utils.logging")


async def _resolve_log_channel(
    bot: discord.Client,
    guild: discord.Guild,
    channel_id: int,
) -> discord.abc.Messageable | None:
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except (discord.Forbidden, discord.HTTPException, discord.NotFound):
            logger.exception(
                "No se pudo obtener el canal de logs %s del servidor %s.",
                channel_id,
                guild.id,
            )
            return None
    if getattr(channel, "guild", None) is not None and channel.guild.id != guild.id:
        logger.error(
            "El canal de logs %s no pertenece al servidor %s.",
            channel_id,
            guild.id,
        )
        return None
    if not isinstance(channel, discord.abc.Messageable):
        logger.error(
            "El ID %s no corresponde a un canal de mensajes del servidor %s.",
            channel_id,
            guild.id,
        )
        return None
    return channel


async def send_log(
    bot: discord.Client,
    guild: discord.Guild,
    title: str,
    *,
    description: str | None = None,
    color: discord.Colour = INFO_COLOR,
    fields: list[tuple[str, str, bool]] | None = None,
) -> None:
    """Publica un embed de log si el sistema de logs está activo en el servidor."""
    config = bot.guild_config.get(guild.id)
    if not config.system_active("logs") or config.logs_channel_id is None:
        return

    channel = await _resolve_log_channel(bot, guild, config.logs_channel_id)
    if channel is None:
        return

    footer = bot.user.name if bot.user is not None else "Bot de Discord"
    embed = build_embed(title, description, color=color, footer=footer)
    for name, value, inline in fields or []:
        embed.add_field(name=name, value=value[:1024], inline=inline)
    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        logger.exception(
            "No se pudo enviar un log al canal %s del servidor %s.",
            config.logs_channel_id,
            guild.id,
        )


def is_staff(member: discord.Member) -> bool:
    """Un miembro con capacidad de moderar queda exento de AutoMod."""
    return bool(
        member.guild_permissions.administrator
        or member.guild_permissions.manage_guild
        or member.guild_permissions.manage_messages
        or member.guild_permissions.ban_members
        or member.guild_permissions.kick_members
    )


async def notify_user(
    bot: discord.Client,
    member: discord.Member,
    title: str,
    description: str,
    embed_color: discord.Colour,
) -> None:
    """Envía una notificación privada al usuario sin romper si bloquea DMs."""
    embed = build_embed(title, description, color=embed_color)
    embed.set_footer(text="Mensaje automático del sistema de seguridad")
    try:
        await member.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        logger.info(
            "No se pudo notificar en privado al usuario %s del servidor %s.",
            member.id,
            member.guild.id,
        )


__all__: list[Any] = ["is_staff", "notify_user", "send_log"]