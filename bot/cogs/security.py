"""Sistemas de seguridad: AutoMod, anti-spam, anti-raid e invitaciones."""

from __future__ import annotations

import logging
import re
import time
from datetime import timedelta
from typing import Any, Literal

import discord
from discord import app_commands
from discord.ext import commands

from bot.storage.guild_config import GuildConfig, GuildConfigStore
from bot.utils.embeds import (
    ERROR_COLOR,
    PRIMARY_COLOR,
    WARNING_COLOR,
    build_embed,
)
from bot.utils.logging import is_staff, notify_user, send_log
from bot.utils.safe import safe_listener

logger = logging.getLogger("discord_bot.cogs.security")

URL_PATTERN = re.compile(r"(https?://\S+|www\.\S+)", re.IGNORECASE)


class Security(commands.Cog):
    """AutoMod, anti-spam y anti-raid con config independiente por servidor."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store: GuildConfigStore = bot.guild_config
        self.warnings = bot.warnings
        self._message_history: dict[int, dict[int, list[float]]] = {}
        self._join_history: dict[int, list[float]] = {}
        self._last_raid_log: dict[int, float] = {}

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
            logger.exception("No se pudo enviar el error privado de /security.")

    # ------------------------------------------------------------------
    # Comandos de configuración
    # ------------------------------------------------------------------

    security = app_commands.Group(
        name="security",
        description="Configura los sistemas de seguridad del servidor.",
    )

    @security.command(
        name="status",
        description="Muestra la configuración de seguridad del servidor.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def security_status(self, interaction: discord.Interaction[Any]) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return
        config = self.store.get(guild.id)
        words = ", ".join(f"`{w}`" for w in config.automod_banned_words) or "Ninguna"
        embed = self._embed(
            "Seguridad del servidor",
            f"Configuración actual de **{guild.name}**.",
        )
        embed.add_field(
            name="AutoMod",
            value="✅ Activado" if config.automod_enabled else "⚪ Desactivado",
            inline=True,
        )
        embed.add_field(
            name="Anti-raid",
            value="✅ Activado" if config.anti_raid_enabled else "⚪ Desactivado",
            inline=True,
        )
        embed.add_field(name="Palabras prohibidas", value=words, inline=False)
        embed.add_field(
            name="Límite de spam",
            value=(
                f"{config.automod_spam_threshold} mensajes en "
                f"{config.automod_spam_window} segundos"
            ),
            inline=True,
        )
        embed.add_field(
            name="Menciones máximas",
            value=str(config.automod_max_mentions),
            inline=True,
        )
        embed.add_field(
            name="Enlaces",
            value="Bloqueados" if config.automod_block_links else "Permitidos",
            inline=True,
        )
        embed.add_field(
            name="Anti-raid",
            value=(
                f"{config.anti_raid_join_threshold} entradas en "
                f"{config.anti_raid_window} segundos — acción: "
                f"`{config.anti_raid_action}`"
            ),
            inline=False,
        )
        await interaction.response.send_message(embed=embed)

    @security.command(
        name="automod",
        description="Activa o desactiva el AutoMod (palabras, spam, menciones, enlaces).",
    )
    @app_commands.describe(enabled="True para activar, False para desactivar.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def security_automod(
        self,
        interaction: discord.Interaction[Any],
        enabled: bool,
    ) -> None:
        await self._update_and_reply(
            interaction,
            automod_enabled=enabled,
            title="AutoMod activado" if enabled else "AutoMod desactivado",
            description=(
                "El AutoMod vigilará mensajes, spam, menciones y enlaces."
                if enabled
                else "El AutoMod dejó de vigilar mensajes."
            ),
        )

    @security.command(
        name="words",
        description="Define las palabras prohibidas separadas por comas. Usa 'none' para borrarlas.",
    )
    @app_commands.describe(words="Palabras separadas por coma, o 'none' para vaciar la lista.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def security_words(
        self,
        interaction: discord.Interaction[Any],
        words: str,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return
        cleaned = words.strip()
        if cleaned.lower() == "none":
            await self._update_and_reply(
                interaction,
                automod_banned_words=[],
                title="Lista de palabras vaciada",
                description="Se eliminaron todas las palabras prohibidas.",
            )
            return
        word_list = [w.strip().lower() for w in cleaned.split(",") if w.strip()]
        if not word_list:
            await self._send_error(
                interaction,
                "Indica al menos una palabra separada por comas.",
            )
            return
        await self._update_and_reply(
            interaction,
            automod_banned_words=word_list,
            title="Palabras prohibidas guardadas",
            description="Lista actual: " + ", ".join(f"`{w}`" for w in word_list),
        )

    @security.command(
        name="spam",
        description="Configura el límite de spam: N mensajes en X segundos.",
    )
    @app_commands.describe(
        threshold="Número de mensajes que disparan la alerta (2 a 50).",
        window="Ventana en segundos (3 a 600).",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def security_spam(
        self,
        interaction: discord.Interaction[Any],
        threshold: app_commands.Range[int, 2, 50],
        window: app_commands.Range[int, 3, 600],
    ) -> None:
        await self._update_and_reply(
            interaction,
            automod_spam_threshold=threshold,
            automod_spam_window=window,
            title="Límite de spam actualizado",
            description=f"{threshold} mensajes en {window} segundos.",
        )

    @security.command(
        name="mentions",
        description="Configura el máximo de menciones permitidas por mensaje.",
    )
    @app_commands.describe(maximum="Máximo de menciones (1 a 50).")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def security_mentions(
        self,
        interaction: discord.Interaction[Any],
        maximum: app_commands.Range[int, 1, 50],
    ) -> None:
        await self._update_and_reply(
            interaction,
            automod_max_mentions=maximum,
            title="Límite de menciones actualizado",
            description=f"Se permiten hasta {maximum} menciones por mensaje.",
        )

    @security.command(
        name="links",
        description="Bloquea o permite los enlaces en los mensajes.",
    )
    @app_commands.describe(blocked="True para bloquear enlaces, False para permitirlos.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def security_links(
        self,
        interaction: discord.Interaction[Any],
        blocked: bool,
    ) -> None:
        await self._update_and_reply(
            interaction,
            automod_block_links=blocked,
            title="Enlaces bloqueados" if blocked else "Enlaces permitidos",
            description=(
                "Los mensajes con enlaces se eliminarán."
                if blocked
                else "Los enlaces ya no se bloquean."
            ),
        )

    @security.command(
        name="anti_raid",
        description="Configura la detección de entradas masivas.",
    )
    @app_commands.describe(
        enabled="True para activar la detección de raids.",
        threshold="Número de entradas en la ventana que dispara la alerta (3 a 100).",
        window="Ventana en segundos (5 a 600).",
        action="Acción: none (solo aviso), kick o timeout.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def security_anti_raid(
        self,
        interaction: discord.Interaction[Any],
        enabled: bool,
        threshold: app_commands.Range[int, 3, 100],
        window: app_commands.Range[int, 5, 600],
        action: Literal["none", "kick", "timeout"],
    ) -> None:
        await self._update_and_reply(
            interaction,
            anti_raid_enabled=enabled,
            anti_raid_join_threshold=threshold,
            anti_raid_window=window,
            anti_raid_action=action,
            title="Anti-raid actualizado",
            description=(
                f"**Estado:** {'✅ Activado' if enabled else '⚪ Desactivado'}\n"
                f"**Umbral:** {threshold} entradas en {window} segundos\n"
                f"**Acción:** `{action}`"
            ),
        )

    async def _update_and_reply(
        self,
        interaction: discord.Interaction[Any],
        title: str,
        description: str,
        **changes: object,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return
        try:
            await self.store.update(guild.id, **changes)
            await interaction.response.send_message(
                embed=self._embed(title, description)
            )
        except (OSError, ValueError, discord.HTTPException):
            logger.exception(
                "No se pudo guardar la seguridad del servidor %s.",
                guild.id,
            )
            await self._send_error(
                interaction,
                "No se pudo guardar la configuración. Inténtalo nuevamente.",
            )

    # ------------------------------------------------------------------
    # Anti-spam: detección
    # ------------------------------------------------------------------

    def _check_spam(
        self,
        guild_id: int,
        user_id: int,
        config: GuildConfig,
    ) -> str | None:
        now = time.time()
        cutoff = now - config.automod_spam_window
        history = self._message_history.setdefault(guild_id, {}).setdefault(user_id, [])
        history[:] = [stamp for stamp in history if stamp > cutoff]
        history.append(now)
        if len(history) >= config.automod_spam_threshold:
            return (
                f"Spam: {len(history)} mensajes en {config.automod_spam_window} segundos"
            )
        return None

    async def _delete_message(self, message: discord.Message) -> None:
        if message.guild is None:
            return
        bot_member = message.guild.me
        if bot_member is None or not bot_member.guild_permissions.manage_messages:
            return
        try:
            await message.delete()
        except (discord.Forbidden, discord.HTTPException, discord.NotFound):
            logger.exception(
                "No se pudo eliminar un mensaje de AutoMod en el servidor %s.",
                message.guild.id,
            )

    @commands.Cog.listener()
    @safe_listener
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or message.webhook_id:
            return
        author = message.author
        # El AutoMod necesita conocer los permisos del autor. Si el autor no es
        # un miembro en caché (falta el intent de miembros o salió del server),
        # se omite para no romper el flujo.
        if getattr(author, "guild_permissions", None) is None:
            return

        config = self.store.get(message.guild.id)
        if not config.automod_enabled:
            return
        if is_staff(author):
            return

        violation: str | None = None
        lower = message.content.lower()
        for word in config.automod_banned_words:
            if word in lower:
                violation = f"Palabra prohibida: `{word}`"
                break
        if violation is None and config.automod_block_links and URL_PATTERN.search(message.content):
            violation = "Enlaces no permitidos"
        if violation is None and len(message.mentions) > config.automod_max_mentions:
            violation = f"Demasiadas menciones ({len(message.mentions)})"
        if violation is None:
            violation = self._check_spam(message.guild.id, author.id, config)

        if violation is None:
            return

        await self._delete_message(message)
        try:
            await self.warnings.add(
                message.guild.id,
                author.id,
                self.bot.user.id if self.bot.user is not None else 0,
                f"AutoMod: {violation}",
            )
        except OSError:
            logger.exception("No se pudo persistir un warning de AutoMod.")

        author_mention = getattr(author, "mention", None) or f"`{author.id}`"
        await send_log(
            self.bot,
            message.guild,
            "AutoMod: mensaje eliminado",
            color=WARNING_COLOR,
            fields=[
                ("Autor", author_mention, True),
                ("Canal", message.channel.mention, True),
                ("Motivo", violation, False),
            ],
        )
        await notify_user(
            self.bot,
            author,
            "Mensaje eliminado por AutoMod",
            f"Tu mensaje en {message.guild.name} fue eliminado.\n**Motivo:** {violation}",
            WARNING_COLOR,
        )

    # ------------------------------------------------------------------
    # Anti-raid: detección de entradas masivas
    # ------------------------------------------------------------------

    @commands.Cog.listener()
    @safe_listener
    async def on_member_join(self, member: discord.Member) -> None:
        guild = member.guild
        config = self.store.get(guild.id)
        if not config.anti_raid_enabled:
            return

        now = time.time()
        cutoff = now - config.anti_raid_window
        history = self._join_history.setdefault(guild.id, [])
        history[:] = [stamp for stamp in history if stamp > cutoff]
        history.append(now)

        if len(history) < config.anti_raid_join_threshold:
            return

        last_log = self._last_raid_log.get(guild.id, 0.0)
        if now - last_log >= config.anti_raid_window:
            self._last_raid_log[guild.id] = now
            await send_log(
                self.bot,
                guild,
                "Posible raid detectado",
                color=ERROR_COLOR,
                fields=[
                    ("Entradas", f"{len(history)} en {config.anti_raid_window}s", True),
                    ("Acción", f"`{config.anti_raid_action}`", True),
                    ("Nota", "Revisa la actividad del servidor.", False),
                ],
            )

        if config.anti_raid_action == "none":
            return
        if is_staff(member):
            return

        bot_member = guild.me
        if bot_member is None or member.top_role >= bot_member.top_role:
            return

        if config.anti_raid_action == "kick":
            if not bot_member.guild_permissions.kick_members:
                return
            try:
                await member.kick(reason="Anti-raid: entradas masivas detectadas")
            except (discord.Forbidden, discord.HTTPException):
                logger.exception(
                    "No se pudo expulsar por anti-raid al usuario %s del servidor %s.",
                    member.id,
                    guild.id,
                )
        elif config.anti_raid_action == "timeout":
            if not bot_member.guild_permissions.moderate_members:
                return
            try:
                await member.timeout(
                    timedelta(hours=1),
                    reason="Anti-raid: entradas masivas detectadas",
                )
            except (discord.Forbidden, discord.HTTPException):
                logger.exception(
                    "No se pudo aplicar timeout por anti-raid al usuario %s del servidor %s.",
                    member.id,
                    guild.id,
                )

    # ------------------------------------------------------------------
    # Protección de invitaciones
    # ------------------------------------------------------------------

    invites = app_commands.Group(
        name="invites",
        description="Gestiona la protección contra invitaciones no autorizadas.",
        parent=security,
    )

    @invites.command(name="enable", description="Activa la protección de invitaciones.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def invites_enable(self, interaction: discord.Interaction[Any]) -> None:
        await self._update_and_reply(
            interaction,
            invites_enabled=True,
            title="Protección de invitaciones activada",
            description="Se monitorearán las invitaciones creadas en el servidor.",
        )

    @invites.command(name="disable", description="Desactiva la protección de invitaciones.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def invites_disable(self, interaction: discord.Interaction[Any]) -> None:
        await self._update_and_reply(
            interaction,
            invites_enabled=False,
            title="Protección de invitaciones desactivada",
            description="Ya no se monitorean las invitaciones.",
        )

    @invites.command(
        name="mode",
        description="Configura el modo de protección de invitaciones.",
    )
    @app_commands.describe(
        modo="log (registrar), block (bloquear no autorizadas), whitelist (solo códigos permitidos)."
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def invites_mode(
        self,
        interaction: discord.Interaction[Any],
        modo: Literal["log", "block", "whitelist"],
    ) -> None:
        descriptions = {
            "log": "Se registrarán todas las invitaciones en el canal de logs.",
            "block": "Se eliminarán invitaciones no autorizadas y se alertará al staff.",
            "whitelist": "Solo se permitirán códigos en la lista blanca.",
        }
        await self._update_and_reply(
            interaction,
            invites_mode=modo,
            title=f"Modo de invitaciones: `{modo}`",
            description=descriptions[modo],
        )

    @invites.command(
        name="whitelist",
        description="Gestiona la lista blanca de códigos de invitación.",
    )
    @app_commands.describe(
        accion="add, remove o list.",
        codigo="Código de invitación (para add/remove).",
    )
    @app_commands.choices(
        accion=[
            app_commands.Choice(name="add — Agregar código", value="add"),
            app_commands.Choice(name="remove — Quitar código", value="remove"),
            app_commands.Choice(name="list — Ver lista", value="list"),
        ]
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def invites_whitelist(
        self,
        interaction: discord.Interaction[Any],
        accion: app_commands.Choice[str],
        codigo: str | None = None,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        config = self.store.get(guild.id)

        if accion.value == "list":
            codes = ", ".join(f"`{c}`" for c in config.invites_whitelist) or "Vacía"
            embed = self._embed(
                "Lista blanca de invitaciones",
                f"Códigos permitidos: {codes}",
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        if codigo is None:
            await self._send_error(interaction, "Debes indicar un código de invitación.")
            return

        cleaned = codigo.strip().lower()
        if accion.value == "add":
            new_list = list(config.invites_whitelist)
            if cleaned in new_list:
                await self._send_error(interaction, f"El código `{cleaned}` ya está en la lista.")
                return
            new_list.append(cleaned)
            await self._update_and_reply(
                interaction,
                invites_whitelist=new_list,
                title="Código agregado",
                description=f"`{cleaned}` agregado a la lista blanca.",
            )
        elif accion.value == "remove":
            new_list = [c for c in config.invites_whitelist if c != cleaned]
            if len(new_list) == len(config.invites_whitelist):
                await self._send_error(interaction, f"El código `{cleaned}` no está en la lista.")
                return
            await self._update_and_reply(
                interaction,
                invites_whitelist=new_list,
                title="Código eliminado",
                description=f"`{cleaned}` eliminado de la lista blanca.",
            )

    @invites.command(name="logs", description="Muestra las invitaciones activas del servidor.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def invites_logs(self, interaction: discord.Interaction[Any]) -> None:
        guild = interaction.guild
        if guild is None:
            return
        try:
            invites = await guild.invites()
        except discord.Forbidden:
            await self._send_error(interaction, "No tengo permisos para ver las invitaciones.")
            return

        if not invites:
            embed = self._embed("Invitaciones", "No hay invitaciones activas.")
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        lines = []
        for inv in sorted(invites, key=lambda i: i.uses, reverse=True)[:15]:
            inviter = inv.inviter
            inviter_text = inviter.display_name if inviter else "Desconocido"
            uses = f"{inv.uses}/{inv.max_uses}" if inv.max_uses else f"{inv.uses}"
            lines.append(
                f"`{inv.code}` — {inviter_text} — "
                f"{uses} usos — <#{inv.channel.id}>"
            )
        embed = self._embed(
            "Invitaciones activas",
            "\n".join(lines),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @commands.Cog.listener()
    @safe_listener
    async def on_invite_create(self, invite: discord.Invite) -> None:
        guild = invite.guild
        if guild is None:
            return
        config = self.store.get(guild.id)
        if not config.invites_enabled:
            return

        inviter = invite.inviter
        inviter_text = inviter.mention if inviter else "Desconocido"
        inviter_id = inviter.id if inviter else 0

        await send_log(
            self.bot,
            guild,
            "Invitación creada",
            color=WARNING_COLOR,
            fields=[
                ("Código", f"`{invite.code}`", True),
                ("Creada por", inviter_text, True),
                ("Canal", f"<#{invite.channel.id}>", True),
                ("Usos", str(invite.uses), True),
            ],
        )

        if config.invites_mode == "block":
            is_authorized = False
            if inviter and inviter.guild_permissions.manage_guild or invite.code in config.invites_whitelist or inviter and str(inviter_id) in config.invites_whitelist:
                is_authorized = True

            if not is_authorized:
                try:
                    await invite.delete(reason="Invitación no autorizada (modo block)")
                    await send_log(
                        self.bot,
                        guild,
                        "Invitación eliminada",
                        color=ERROR_COLOR,
                        description=(
                            f"Se eliminó la invitación `{invite.code}` "
                            f"creada por {inviter_text}."
                        ),
                    )
                except (discord.Forbidden, discord.HTTPException):
                    logger.exception(
                        "No se pudo eliminar la invitación %s en %s.",
                        invite.code,
                        guild.id,
                    )

        elif config.invites_mode == "whitelist":
            is_authorized = False
            if inviter and inviter.guild_permissions.manage_guild or invite.code in config.invites_whitelist or inviter and str(inviter_id) in config.invites_whitelist:
                is_authorized = True

            if not is_authorized:
                await send_log(
                    self.bot,
                    guild,
                    "Invitación no autorizada detectada",
                    color=ERROR_COLOR,
                    description=(
                        f"La invitación `{invite.code}` de {inviter_text} "
                        f"no está en la lista blanca."
                    ),
                )


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(Security(bot))