"""Sistemas públicos de bienvenida, salida y auditoría del servidor."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import discord
from discord.ext import commands

from bot.utils.embeds import (
    ERROR_COLOR,
    INFO_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
    build_embed,
)
from bot.utils.safe import safe_listener

logger = logging.getLogger("discord_bot.cogs.events")

WELCOME_COLOR = SUCCESS_COLOR
LEAVE_COLOR = WARNING_COLOR
LOG_COLOR = INFO_COLOR
MODERATION_COLOR = ERROR_COLOR


class ServerEvents(commands.Cog):
    """Eventos de servidor con mensajes públicos y embeds consistentes."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.guild_config = bot.guild_config

    def _footer_name(self) -> str:
        return self.bot.user.name if self.bot.user is not None else "Bot de Discord"

    def _embed(
        self,
        title: str,
        *,
        description: str | None = None,
        color: discord.Colour = LOG_COLOR,
    ) -> discord.Embed:
        return build_embed(
            title,
            description,
            color=color,
            footer=self._footer_name(),
        )

    async def _get_channel(
        self,
        guild: discord.Guild,
        channel_id: int,
    ) -> discord.abc.Messageable | None:
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except (discord.Forbidden, discord.HTTPException, discord.NotFound):
                logger.exception("No se pudo obtener el canal configurado %s.", channel_id)
                return None

        if getattr(channel, "guild", None) is not None and channel.guild.id != guild.id:
            logger.error(
                "El canal %s no pertenece al servidor %s.",
                channel_id,
                guild.id,
            )
            return None
        if not isinstance(channel, discord.abc.Messageable):
            logger.error("El ID %s no corresponde a un canal de mensajes.", channel_id)
            return None
        return channel

    async def _send_public(
        self,
        guild: discord.Guild,
        channel_id: int | None,
        embed: discord.Embed,
    ) -> None:
        if channel_id is None:
            return
        channel = await self._get_channel(guild, channel_id)
        if channel is None:
            return
        try:
            await channel.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException):
            logger.exception("No se pudo enviar un embed al canal %s.", channel_id)

    async def _send_log(
        self,
        guild: discord.Guild,
        title: str,
        *,
        description: str | None = None,
        color: discord.Colour = LOG_COLOR,
        fields: list[tuple[str, str, bool]] | None = None,
    ) -> None:
        from bot.utils.logging import send_log

        await send_log(
            self.bot,
            guild,
            title,
            description=description,
            color=color,
            fields=fields,
        )

    @staticmethod
    def _short_text(value: str | None, fallback: str, limit: int = 1024) -> str:
        text = (value or "").strip()
        if not text:
            return fallback
        if len(text) > limit:
            return f"{text[: limit - 3]}..."
        return text

    @staticmethod
    def _render_template(
        template: str | None,
        *,
        member: discord.Member | discord.User,
        server_name: str,
        member_count: int,
    ) -> str | None:
        """Sustituye las variables de un mensaje personalizado."""
        if template is None:
            return None
        return (
            template.replace("{user}", member.mention)
            .replace("{username}", getattr(member, "display_name", member.name))
            .replace("{server}", server_name)
            .replace("{memberCount}", f"{member_count:,}")
        )

    @staticmethod
    def _is_recent(entry: discord.AuditLogEntry, seconds: int = 20) -> bool:
        return discord.utils.utcnow() - entry.created_at <= timedelta(seconds=seconds)

    async def _recent_audit_entry(
        self,
        guild: discord.Guild,
        action: discord.AuditLogAction,
        target_id: int,
    ) -> discord.AuditLogEntry | None:
        bot_member = guild.me
        if bot_member is not None and not bot_member.guild_permissions.view_audit_log:
            return None

        try:
            async for entry in guild.audit_logs(limit=10, action=action):
                if getattr(entry.target, "id", None) == target_id and self._is_recent(entry):
                    return entry
        except (discord.Forbidden, discord.HTTPException):
            logger.warning(
                "No se pudo consultar el registro de auditoría de %s.",
                guild.id,
            )
        return None

    @commands.Cog.listener()
    @safe_listener
    async def on_member_join(self, member: discord.Member) -> None:
        config = self.guild_config.get(member.guild.id)
        current_members = member.guild.member_count or 0
        if config.system_active("welcome"):
            description = self._render_template(
                config.welcome_message,
                member=member,
                server_name=member.guild.name,
                member_count=current_members,
            ) or f"Te damos la bienvenida, {member.mention}."
            embed = self._embed(
                "Bienvenido al servidor",
                description=description,
                color=WELCOME_COLOR,
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(name="Nombre", value=member.display_name, inline=True)
            embed.add_field(name="ID", value=f"`{member.id}`", inline=True)
            embed.add_field(
                name="Fecha de entrada",
                value=discord.utils.format_dt(discord.utils.utcnow(), style="F"),
                inline=False,
            )
            embed.add_field(
                name="Miembros actuales",
                value=f"{current_members:,}",
                inline=True,
            )
            await self._send_public(
                member.guild,
                config.welcome_channel_id,
                embed,
            )
        await self._send_log(
            member.guild,
            "Usuario incorporado",
            fields=[
                ("Usuario", member.mention, True),
                ("Nombre", member.display_name, True),
                ("ID", f"`{member.id}`", True),
                ("Miembros actuales", f"{current_members:,}", True),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_member_remove(self, member: discord.Member) -> None:
        config = self.guild_config.get(member.guild.id)
        remaining_members = max((member.guild.member_count or 1) - 1, 0)
        if config.system_active("leave"):
            description = self._render_template(
                config.leave_message,
                member=member,
                server_name=member.guild.name,
                member_count=remaining_members,
            ) or f"{member.display_name} ya no forma parte del servidor."
            embed = self._embed(
                "Un miembro ha salido",
                description=description,
                color=LEAVE_COLOR,
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.add_field(name="Nombre", value=member.display_name, inline=True)
            embed.add_field(name="ID", value=f"`{member.id}`", inline=True)
            embed.add_field(
                name="Miembros restantes",
                value=f"{remaining_members:,}",
                inline=True,
            )
            await self._send_public(
                member.guild,
                config.leave_channel_id,
                embed,
            )
        await self._send_log(
            member.guild,
            "Usuario salió del servidor",
            fields=[
                ("Nombre", member.display_name, True),
                ("ID", f"`{member.id}`", True),
                ("Miembros restantes", f"{remaining_members:,}", True),
            ],
        )

        # Un kick también emite on_member_remove. Se consulta la auditoría
        # para diferenciarlo de una salida voluntaria.
        await asyncio.sleep(1)
        entry = await self._recent_audit_entry(
            member.guild,
            discord.AuditLogAction.kick,
            member.id,
        )
        if entry is not None:
            await self._send_log(
                member.guild,
                "Usuario expulsado",
                color=MODERATION_COLOR,
                fields=[
                    ("Usuario", member.display_name, True),
                    ("ID", f"`{member.id}`", True),
                    (
                        "Moderador",
                        getattr(entry.user, "mention", str(entry.user)),
                        True,
                    ),
                    ("Motivo", self._short_text(entry.reason, "Sin motivo indicado")),
                ],
            )

    @commands.Cog.listener()
    @safe_listener
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        await self._send_log(
            message.guild,
            "Mensaje eliminado",
            color=MODERATION_COLOR,
            fields=[
                ("Autor", message.author.mention, True),
                ("Canal", message.channel.mention, True),
                ("ID del mensaje", f"`{message.id}`", True),
                (
                    "Contenido",
                    self._short_text(
                        message.content,
                        "Contenido no disponible o eliminado de la caché.",
                    ),
                    False,
                ),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_raw_message_delete(
        self,
        payload: discord.RawMessageDeleteEvent,
    ) -> None:
        # El evento normal cubre mensajes en caché. Este cubre eliminaciones
        # fuera de caché y evita duplicar el registro.
        if payload.cached_message is not None or payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            logger.warning(
                "No se pudo resolver el servidor %s para registrar un mensaje eliminado.",
                payload.guild_id,
            )
            return
        await self._send_log(
            guild,
            "Mensaje eliminado",
            color=MODERATION_COLOR,
            fields=[
                ("Canal", f"<#{payload.channel_id}>", True),
                ("ID del mensaje", f"`{payload.message_id}`", True),
                ("Contenido", "No disponible: el mensaje no estaba en caché.", False),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_message_edit(
        self,
        before: discord.Message,
        after: discord.Message,
    ) -> None:
        if before.author.bot or before.guild is None or before.content == after.content:
            return
        await self._send_log(
            before.guild,
            "Mensaje editado",
            fields=[
                ("Autor", before.author.mention, True),
                ("Canal", before.channel.mention, True),
                ("ID del mensaje", f"`{before.id}`", True),
                (
                    "Antes",
                    self._short_text(before.content, "Contenido no disponible."),
                    False,
                ),
                (
                    "Después",
                    self._short_text(after.content, "Contenido no disponible."),
                    False,
                ),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_member_ban(self, guild: discord.Guild, user: discord.User) -> None:
        entry = await self._recent_audit_entry(
            guild,
            discord.AuditLogAction.ban,
            user.id,
        )
        await self._send_log(
            guild,
            "Usuario baneado",
            color=MODERATION_COLOR,
            fields=[
                ("Usuario", getattr(user, "mention", user.name), True),
                ("ID", f"`{user.id}`", True),
                (
                    "Moderador",
                    (
                        getattr(entry.user, "mention", str(entry.user))
                        if entry is not None
                        else "No disponible"
                    ),
                    True,
                ),
                (
                    "Motivo",
                    self._short_text(
                        entry.reason if entry is not None else None,
                        "Sin motivo indicado",
                    ),
                    False,
                ),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_member_update(
        self,
        before: discord.Member,
        after: discord.Member,
    ) -> None:
        before_timeout = getattr(before, "communication_disabled_until", None)
        after_timeout = getattr(after, "communication_disabled_until", None)
        if before_timeout == after_timeout:
            return

        title = "Mute aplicado" if after_timeout is not None else "Mute retirado"
        timeout_text = (
            discord.utils.format_dt(after_timeout, style="F")
            if after_timeout is not None
            else "El timeout fue retirado."
        )
        await self._send_log(
            after.guild,
            title,
            color=MODERATION_COLOR,
            fields=[
                ("Usuario", after.mention, True),
                ("ID", f"`{after.id}`", True),
                ("Válido hasta", timeout_text, False),
            ],
        )

    async def log_warn(
        self,
        member: discord.Member,
        moderator: discord.Member | discord.User,
        reason: str,
    ) -> None:
        """Registra un warn para futuros comandos o módulos de moderación."""

        await self._send_log(
            member.guild,
            "Warn aplicado",
            color=MODERATION_COLOR,
            fields=[
                ("Usuario", member.mention, True),
                ("ID", f"`{member.id}`", True),
                ("Moderador", moderator.mention, True),
                ("Motivo", self._short_text(reason, "Sin motivo indicado"), False),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_guild_update(
        self,
        before: discord.Guild,
        after: discord.Guild,
    ) -> None:
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Nombre: `{before.name}` → `{after.name}`")
        if before.verification_level != after.verification_level:
            changes.append(
                "Verificación: "
                f"`{before.verification_level.name}` → `{after.verification_level.name}`"
            )
        if before.icon != after.icon:
            changes.append("Icono del servidor actualizado.")
        if before.banner != after.banner:
            changes.append("Banner del servidor actualizado.")
        if before.description != after.description:
            changes.append("Descripción del servidor actualizada.")
        if not changes:
            return
        await self._send_log(
            after.guild,
            "Cambios importantes del servidor",
            fields=[("Cambios", "\n".join(changes), False)],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        await self._send_log(
            channel.guild,
            "Canal creado",
            fields=[
                ("Canal", channel.mention, True),
                ("Nombre", channel.name, True),
                ("Tipo", str(channel.type).replace("_", " ").title(), True),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self._send_log(
            channel.guild,
            "Canal eliminado",
            color=MODERATION_COLOR,
            fields=[
                ("Nombre", channel.name, True),
                ("ID", f"`{channel.id}`", True),
                ("Tipo", str(channel.type).replace("_", " ").title(), True),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_guild_channel_update(
        self,
        before: discord.abc.GuildChannel,
        after: discord.abc.GuildChannel,
    ) -> None:
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Nombre: `{before.name}` → `{after.name}`")
        if before.category_id != after.category_id:
            changes.append("Categoría actualizada.")
        if not changes:
            return
        await self._send_log(
            after.guild,
            "Canal actualizado",
            fields=[
                ("Canal", after.mention, True),
                ("Cambios", "\n".join(changes), False),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_guild_role_create(self, role: discord.Role) -> None:
        await self._send_log(
            role.guild,
            "Rol creado",
            fields=[
                ("Rol", role.mention, True),
                ("Nombre", role.name, True),
                ("ID", f"`{role.id}`", True),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        await self._send_log(
            role.guild,
            "Rol eliminado",
            color=MODERATION_COLOR,
            fields=[
                ("Nombre", role.name, True),
                ("ID", f"`{role.id}`", True),
            ],
        )

    @commands.Cog.listener()
    @safe_listener
    async def on_guild_role_update(
        self,
        before: discord.Role,
        after: discord.Role,
    ) -> None:
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Nombre: `{before.name}` → `{after.name}`")
        if before.permissions != after.permissions:
            changes.append("Permisos del rol actualizados.")
        if before.colour != after.colour:
            changes.append("Color del rol actualizado.")
        if not changes:
            return
        await self._send_log(
            after.guild,
            "Rol actualizado",
            fields=[
                ("Rol", after.mention, True),
                ("Cambios", "\n".join(changes), False),
            ],
        )


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(ServerEvents(bot))