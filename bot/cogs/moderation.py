"""Comandos slash de moderación profesional."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from bot.storage.guild_config import GuildConfig
from bot.utils.embeds import (
    ERROR_COLOR,
    SUCCESS_COLOR,
    WARNING_COLOR,
    build_embed,
)

logger = logging.getLogger("discord_bot.cogs.moderation")

MODERATION_COLOR = ERROR_COLOR


class Moderation(commands.Cog):
    """Acciones administrativas con comprobaciones y auditoría pública."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.guild_config = bot.guild_config
        self.warnings = bot.warnings

    def _footer_name(self) -> str:
        return self.bot.user.name if self.bot.user is not None else "Bot de Discord"

    async def _get_mute_role(
        self,
        interaction: discord.Interaction[Any],
        config: GuildConfig,
    ) -> discord.Role | None:
        """Devuelve el rol mute del servidor, validando jerarquía del bot."""
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return None
        if config.mute_role_id is None:
            await self._send_error(
                interaction,
                "No hay rol de mute configurado en este servidor. "
                "Configúralo con `/config mute_role`.",
            )
            return None
        mute_role = guild.get_role(config.mute_role_id)
        if mute_role is None:
            await self._send_error(
                interaction,
                f"No existe el rol mute configurado `{config.mute_role_id}`.",
            )
            return None
        bot_member = guild.me
        if bot_member is None or mute_role >= bot_member.top_role:
            await self._send_error(
                interaction,
                "El rol mute debe estar por debajo del rol más alto del bot.",
            )
            return None
        return mute_role

    def _embed(
        self,
        title: str,
        description: str,
        *,
        color: discord.Colour = SUCCESS_COLOR,
    ) -> discord.Embed:
        return build_embed(title, description, color=color, footer=self._footer_name())

    async def _send_error(
        self,
        interaction: discord.Interaction[Any],
        description: str,
    ) -> None:
        embed = self._embed(
            "No se pudo ejecutar la moderación",
            description,
            color=MODERATION_COLOR,
        )
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            logger.exception("No se pudo enviar el error privado de moderación.")

    async def _send_log(
        self,
        *,
        action: str,
        target: str,
        target_id: int | str,
        moderator: discord.Member | discord.User,
        reason: str,
        color: discord.Colour = MODERATION_COLOR,
    ) -> None:
        """Publica una auditoría completa en el canal de logs configurado."""

        guild = moderator.guild if isinstance(moderator, discord.Member) else None
        if guild is None:
            logger.warning("No se pudo determinar el servidor para un log de moderación.")
            return

        channel_id = self.guild_config.get(guild.id).logs_channel_id
        if channel_id is None:
            return

        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except (discord.Forbidden, discord.HTTPException, discord.NotFound):
                logger.exception(
                    "No se pudo obtener el canal de logs %s.",
                    channel_id,
                )
                return

        if getattr(channel, "guild", None) is not None and channel.guild.id != guild.id:
            logger.error("El canal de logs %s no pertenece al servidor %s.", channel_id, guild.id)
            return
        if not isinstance(channel, discord.abc.Messageable):
            logger.error("El canal de logs configurado no permite enviar mensajes.")
            return

        embed = self._embed(
            f"Moderación: {action}",
            f"Se registró la acción **{action.lower()}**.",
            color=color,
        )
        embed.add_field(name="Usuario afectado", value=target, inline=True)
        embed.add_field(name="ID del usuario", value=f"`{target_id}`", inline=True)
        embed.add_field(name="Moderador", value=moderator.mention, inline=True)
        embed.add_field(name="Razón", value=reason[:1024], inline=False)

        try:
            await channel.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException):
            logger.exception("No se pudo publicar el log de moderación.")

    @staticmethod
    def _reason(reason: str) -> str:
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValueError("Debes indicar una razón para esta acción.")
        if len(clean_reason) > 512:
            raise ValueError("La razón no puede superar los 512 caracteres.")
        return clean_reason

    async def _validate_target(
        self,
        interaction: discord.Interaction[Any],
        target: discord.Member,
    ) -> bool:
        guild = interaction.guild
        moderator = interaction.user
        if guild is None or not isinstance(moderator, discord.Member):
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return False
        if target.id == moderator.id:
            await self._send_error(
                interaction,
                "No puedes aplicar esta acción sobre ti mismo.",
            )
            return False
        if target.id == guild.owner_id:
            await self._send_error(
                interaction,
                "El propietario del servidor no puede ser moderado por este comando.",
            )
            return False

        bot_member = guild.me
        if bot_member is None or target.top_role >= bot_member.top_role:
            await self._send_error(
                interaction,
                "No puedo moderar a ese usuario porque su rol es igual o superior "
                "al mío.",
            )
            return False
        if (
            not moderator.guild_permissions.administrator
            and target.top_role >= moderator.top_role
        ):
            await self._send_error(
                interaction,
                "No puedes moderar a un usuario con un rol igual o superior al tuyo.",
            )
            return False
        return True

    async def _action_error(
        self,
        interaction: discord.Interaction[Any],
        error: Exception,
        action: str,
    ) -> None:
        logger.exception("Error al ejecutar /%s.", action, exc_info=error)
        if isinstance(error, discord.Forbidden):
            message = "Discord rechazó la acción por falta de permisos o jerarquía."
        elif isinstance(error, discord.NotFound):
            message = "El usuario o recurso indicado no fue encontrado."
        elif isinstance(error, discord.HTTPException):
            message = "Discord no pudo completar la acción. Inténtalo nuevamente."
        else:
            message = "Ocurrió un error inesperado. El equipo ya fue notificado."
        await self._send_error(interaction, message)

    @app_commands.command(
        name="warn",
        description="Registra una advertencia para un usuario.",
    )
    @app_commands.describe(
        member="Usuario que recibirá la advertencia.",
        reason="Razón obligatoria de la advertencia.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def warn(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
        reason: str,
    ) -> None:
        try:
            clean_reason = self._reason(reason)
            if not await self._validate_target(interaction, member):
                return
            moderator = interaction.user
            if not isinstance(moderator, discord.Member):
                return
            await self.warnings.add(
                member.guild.id,
                member.id,
                moderator.id,
                clean_reason,
            )
            count = len(self.warnings.list_for(member.guild.id, member.id))
            await self._send_log(
                action="Warn",
                target=member.mention,
                target_id=member.id,
                moderator=moderator,
                reason=clean_reason,
                color=WARNING_COLOR,
            )
            await interaction.response.send_message(
                embed=self._embed(
                    "Advertencia registrada",
                    f"{member.mention} recibió una advertencia.\n"
                    f"**Razón:** {clean_reason}\n"
                    f"**Advertencias totales:** {count}",
                    color=WARNING_COLOR,
                )
            )
        except (ValueError, discord.Forbidden, discord.NotFound, discord.HTTPException, OSError) as error:
            if isinstance(error, ValueError):
                await self._send_error(interaction, str(error))
            else:
                await self._action_error(interaction, error, "warn")

    @app_commands.command(
        name="warnings",
        description="Muestra las advertencias registradas de un usuario.",
    )
    @app_commands.describe(member="Usuario cuyas advertencias quieres consultar.")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def warnings(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return

        records = self.warnings.list_for(guild.id, member.id)
        if not records:
            await interaction.response.send_message(
                embed=self._embed(
                    "Sin advertencias",
                    f"{member.mention} no tiene advertencias registradas.",
                    color=SUCCESS_COLOR,
                )
            )
            return

        lines = []
        for index, record in enumerate(records[:15], start=1):
            moderator = self.bot.get_user(record.moderator_id)
            moderator_text = moderator.mention if moderator else f"`{record.moderator_id}`"
            timestamp = record.created_at or "Fecha desconocida"
            lines.append(
                f"**{index}.** {timestamp}\n"
                f"> {record.reason}\n"
                f"> Mod: {moderator_text}"
            )
        embed = self._embed(
            "Advertencias de " + member.display_name,
            f"Total: **{len(records)}**\n\n" + "\n\n".join(lines),
            color=WARNING_COLOR,
        )
        if len(records) > 15:
            embed.add_field(
                name="Nota",
                value=f"Se muestran las 15 más recientes de {len(records)}.",
                inline=False,
            )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name="clearwarnings",
        description="Elimina todas las advertencias registradas de un usuario.",
    )
    @app_commands.describe(member="Usuario al que se le retirarán las advertencias.")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def clearwarnings(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse dentro de un servidor.",
            )
            return
        try:
            removed = await self.warnings.clear(guild.id, member.id)
            await interaction.response.send_message(
                embed=self._embed(
                    "Advertencias eliminadas",
                    f"Se eliminaron **{removed}** advertencia(s) de {member.mention}.",
                    color=SUCCESS_COLOR,
                )
            )
        except (OSError, discord.HTTPException) as error:
            await self._action_error(interaction, error, "clearwarnings")

    @app_commands.command(
        name="kick",
        description="Expulsa a un usuario del servidor.",
    )
    @app_commands.describe(
        member="Usuario que será expulsado.",
        reason="Razón obligatoria de la expulsión.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(kick_members=True)
    @app_commands.checks.has_permissions(kick_members=True)
    async def kick(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
        reason: str,
    ) -> None:
        try:
            clean_reason = self._reason(reason)
            if not await self._validate_target(interaction, member):
                return
            moderator = interaction.user
            if not isinstance(moderator, discord.Member):
                return
            await member.kick(reason=clean_reason)
            await self._send_log(
                action="Kick",
                target=member.mention,
                target_id=member.id,
                moderator=moderator,
                reason=clean_reason,
            )
            await interaction.response.send_message(
                embed=self._embed(
                    "Usuario expulsado",
                    f"{member.mention} fue expulsado correctamente.\n**Razón:** {clean_reason}",
                )
            )
        except (ValueError, discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            if isinstance(error, ValueError):
                await self._send_error(interaction, str(error))
            else:
                await self._action_error(interaction, error, "kick")

    @app_commands.command(
        name="ban",
        description="Banea a un usuario del servidor.",
    )
    @app_commands.describe(
        member="Usuario que será baneado.",
        reason="Razón obligatoria del baneo.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    @app_commands.checks.has_permissions(ban_members=True)
    async def ban(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
        reason: str,
    ) -> None:
        try:
            clean_reason = self._reason(reason)
            if not await self._validate_target(interaction, member):
                return
            moderator = interaction.user
            if not isinstance(moderator, discord.Member):
                return
            await member.ban(reason=clean_reason, delete_message_days=0)
            await self._send_log(
                action="Ban",
                target=member.mention,
                target_id=member.id,
                moderator=moderator,
                reason=clean_reason,
            )
            await interaction.response.send_message(
                embed=self._embed(
                    "Usuario baneado",
                    f"{member.mention} fue baneado correctamente.\n**Razón:** {clean_reason}",
                )
            )
        except (ValueError, discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            if isinstance(error, ValueError):
                await self._send_error(interaction, str(error))
            else:
                await self._action_error(interaction, error, "ban")

    @app_commands.command(
        name="unban",
        description="Retira el baneo usando el ID de un usuario.",
    )
    @app_commands.describe(user_id="ID numérico del usuario baneado.")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    @app_commands.checks.has_permissions(ban_members=True)
    async def unban(
        self,
        interaction: discord.Interaction[Any],
        user_id: str,
    ) -> None:
        try:
            parsed_id = int(user_id.strip())
            if parsed_id <= 0:
                raise ValueError
        except ValueError:
            await self._send_error(interaction, "Debes indicar un ID de usuario válido.")
            return

        try:
            moderator = interaction.user
            if not isinstance(moderator, discord.Member):
                return
            user: discord.User | discord.Object
            try:
                user = await self.bot.fetch_user(parsed_id)
            except discord.NotFound:
                user = discord.Object(id=parsed_id)
            await interaction.guild.unban(user, reason="Desbaneado por moderación")
            target_name = getattr(user, "mention", f"Usuario `{parsed_id}`")
            await self._send_log(
                action="Unban",
                target=target_name,
                target_id=parsed_id,
                moderator=moderator,
                reason="Retiro de baneo solicitado por moderación.",
            )
            await interaction.response.send_message(
                embed=self._embed(
                    "Baneo retirado",
                    f"Se retiró el baneo de {target_name}.",
                )
            )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            await self._action_error(interaction, error, "unban")

    @app_commands.command(
        name="mute",
        description="Aplica el rol de mute configurado a un usuario.",
    )
    @app_commands.describe(
        member="Usuario que será silenciado.",
        reason="Razón obligatoria del mute.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True, manage_roles=True)
    @app_commands.checks.has_permissions(moderate_members=True, manage_roles=True)
    async def mute(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
        reason: str,
    ) -> None:
        try:
            clean_reason = self._reason(reason)
            if not await self._validate_target(interaction, member):
                return
            guild = interaction.guild
            moderator = interaction.user
            if guild is None or not isinstance(moderator, discord.Member):
                return
            mute_role = await self._get_mute_role(
                interaction,
                self.guild_config.get(guild.id),
            )
            if mute_role is None:
                return
            if mute_role in member.roles:
                await self._send_error(interaction, "El usuario ya tiene aplicado el mute.")
                return
            await member.add_roles(mute_role, reason=clean_reason)
            await self._send_log(
                action="Mute",
                target=member.mention,
                target_id=member.id,
                moderator=moderator,
                reason=clean_reason,
            )
            await interaction.response.send_message(
                embed=self._embed(
                    "Mute aplicado",
                    f"{member.mention} recibió el rol de mute.\n**Razón:** {clean_reason}",
                )
            )
        except (ValueError, discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            if isinstance(error, ValueError):
                await self._send_error(interaction, str(error))
            else:
                await self._action_error(interaction, error, "mute")

    @app_commands.command(
        name="unmute",
        description="Retira el rol de mute configurado a un usuario.",
    )
    @app_commands.describe(member="Usuario al que se retirará el mute.")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True, manage_roles=True)
    @app_commands.checks.has_permissions(moderate_members=True, manage_roles=True)
    async def unmute(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
    ) -> None:
        try:
            if not await self._validate_target(interaction, member):
                return
            guild = interaction.guild
            moderator = interaction.user
            if guild is None or not isinstance(moderator, discord.Member):
                return
            mute_role = await self._get_mute_role(
                interaction,
                self.guild_config.get(guild.id),
            )
            if mute_role is None:
                return
            if mute_role not in member.roles:
                await self._send_error(interaction, "El usuario no tiene aplicado el mute.")
                return
            await member.remove_roles(mute_role, reason="Mute retirado por moderación")
            await self._send_log(
                action="Unmute",
                target=member.mention,
                target_id=member.id,
                moderator=moderator,
                reason="Retiro del rol mute solicitado por moderación.",
            )
            await interaction.response.send_message(
                embed=self._embed(
                    "Mute retirado",
                    f"Se retiró el rol de mute a {member.mention}.",
                )
            )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            await self._action_error(interaction, error, "unmute")

    @app_commands.command(
        name="clear",
        description="Borra una cantidad de mensajes del canal actual.",
    )
    @app_commands.describe(
        amount="Cantidad de mensajes a borrar, entre 1 y 100.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def clear(
        self,
        interaction: discord.Interaction[Any],
        amount: app_commands.Range[int, 1, 100],
    ) -> None:
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await self._send_error(
                interaction,
                "Este comando solo puede utilizarse en un canal de texto.",
            )
            return

        try:
            await interaction.response.defer()
            deleted = await channel.purge(
                limit=amount,
                reason=f"Limpieza solicitada por {interaction.user}."
            )
            moderator = interaction.user
            if isinstance(moderator, discord.Member):
                await self._send_log(
                    action="Clear",
                    target=f"Canal {channel.mention}",
                    target_id=channel.id,
                    moderator=moderator,
                    reason=f"Se eliminaron {len(deleted)} mensajes.",
                )
            confirmation = self._embed(
                "Limpieza completada",
                f"Se eliminaron **{len(deleted)}** mensajes de {channel.mention}.",
            )
            await interaction.edit_original_response(embed=confirmation)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            await self._action_error(interaction, error, "clear")

    @app_commands.command(
        name="timeout",
        description="Silencia temporalmente a un usuario durante una duración.",
    )
    @app_commands.describe(
        member="Usuario que será silenciado.",
        minutes="Duración en minutos (1 a 40320, es decir, 28 días).",
        reason="Razón obligatoria del silencio.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def timeout(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
        minutes: app_commands.Range[int, 1, 40320],
        reason: str,
    ) -> None:
        try:
            clean_reason = self._reason(reason)
            if not await self._validate_target(interaction, member):
                return
            moderator = interaction.user
            if not isinstance(moderator, discord.Member):
                return
            until = discord.utils.utcnow() + timedelta(minutes=minutes)
            await member.timeout(until, reason=clean_reason)
            await self._send_log(
                action="Timeout",
                target=member.mention,
                target_id=member.id,
                moderator=moderator,
                reason=clean_reason,
            )
            await interaction.response.send_message(
                embed=self._embed(
                    "Silencio aplicado",
                    f"{member.mention} fue silenciado hasta "
                    f"{discord.utils.format_dt(until, style='F')}.\n"
                    f"**Razón:** {clean_reason}",
                    color=WARNING_COLOR,
                )
            )
        except (ValueError, discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            if isinstance(error, ValueError):
                await self._send_error(interaction, str(error))
            else:
                await self._action_error(interaction, error, "timeout")

    @app_commands.command(
        name="untimeout",
        description="Retira el silencio temporal de un usuario.",
    )
    @app_commands.describe(member="Usuario al que se retirará el silencio.")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def untimeout(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member,
    ) -> None:
        try:
            if not await self._validate_target(interaction, member):
                return
            moderator = interaction.user
            if not isinstance(moderator, discord.Member):
                return
            await member.timeout(None, reason="Silencio retirado por moderación")
            await self._send_log(
                action="Untimeout",
                target=member.mention,
                target_id=member.id,
                moderator=moderator,
                reason="Retiro del silencio solicitado por moderación.",
            )
            await interaction.response.send_message(
                embed=self._embed(
                    "Silencio retirado",
                    f"Se retiró el silencio a {member.mention}.",
                )
            )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            await self._action_error(interaction, error, "untimeout")

    @app_commands.command(
        name="slowmode",
        description="Ajusta el modo lento del canal (0 para desactivarlo).",
    )
    @app_commands.describe(
        channel="Canal objetivo. Por defecto, el canal actual.",
        seconds="Segundos de espera entre mensajes (0 a 21600).",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def slowmode(
        self,
        interaction: discord.Interaction[Any],
        seconds: app_commands.Range[int, 0, 21600],
        channel: discord.TextChannel | None = None,
    ) -> None:
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(
                "El modo lento solo puede aplicarse en canales de texto.",
            )
            return
        try:
            await target.edit(slowmode_delay=seconds)
            moderator = interaction.user
            if isinstance(moderator, discord.Member):
                await self._send_log(
                    action="Slowmode",
                    target=target.mention,
                    target_id=target.id,
                    moderator=moderator,
                    reason=f"Modo lento configurado a {seconds} segundos.",
                )
            state = "desactivado" if seconds == 0 else f"configurado a {seconds} segundos"
            await interaction.response.send_message(
                embed=self._embed(
                    "Modo lento actualizado",
                    f"El modo lento de {target.mention} quedó **{state}**.",
                )
            )
        except (discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            await self._action_error(interaction, error, "slowmode")


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(Moderation(bot))