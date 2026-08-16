"""Comandos slash de moderación profesional."""

from __future__ import annotations

import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from bot.config import Settings

logger = logging.getLogger("discord_bot.cogs.moderation")

SUCCESS_COLOR = discord.Colour.from_rgb(46, 204, 113)
MODERATION_COLOR = discord.Colour.from_rgb(231, 76, 60)
WARNING_COLOR = discord.Colour.from_rgb(241, 196, 15)


class Moderation(commands.Cog):
    """Acciones administrativas con comprobaciones y auditoría pública."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.settings: Settings = bot.settings
        self.guild_config = bot.guild_config

    def _footer_name(self) -> str:
        return self.bot.user.name if self.bot.user is not None else "Bot de Discord"

    def _embed(
        self,
        title: str,
        description: str,
        *,
        color: discord.Colour = SUCCESS_COLOR,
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
                    f"{member.mention} recibió una advertencia.\n**Razón:** {clean_reason}",
                    color=WARNING_COLOR,
                )
            )
        except (ValueError, discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
            if isinstance(error, ValueError):
                await self._send_error(interaction, str(error))
            else:
                await self._action_error(interaction, error, "warn")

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
            mute_role = guild.get_role(self.settings.mute_role_id)
            if mute_role is None:
                await self._send_error(
                    interaction,
                    f"No existe el rol mute configurado `{self.settings.mute_role_id}`.",
                )
                return
            bot_member = guild.me
            if bot_member is None or mute_role >= bot_member.top_role:
                await self._send_error(
                    interaction,
                    "El rol mute debe estar por debajo del rol más alto del bot.",
                )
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
            mute_role = guild.get_role(self.settings.mute_role_id)
            if mute_role is None:
                await self._send_error(
                    interaction,
                    f"No existe el rol mute configurado `{self.settings.mute_role_id}`.",
                )
                return
            bot_member = guild.me
            if bot_member is None or mute_role >= bot_member.top_role:
                await self._send_error(
                    interaction,
                    "El rol mute debe estar por debajo del rol más alto del bot.",
                )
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


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(Moderation(bot))