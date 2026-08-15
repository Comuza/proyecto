"""Comandos slash de utilidad e información para usuarios y servidores."""

from __future__ import annotations

import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from bot import __version__

logger = logging.getLogger("discord_bot.cogs.information")

PRIMARY_COLOR = discord.Colour.from_rgb(88, 101, 242)
SUCCESS_COLOR = discord.Colour.from_rgb(46, 204, 113)
ERROR_COLOR = discord.Colour.from_rgb(231, 76, 60)


class Information(commands.Cog):
    """Comandos públicos de ayuda e información."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _embed(
        self,
        title: str,
        description: str | None = None,
        *,
        color: discord.Colour = PRIMARY_COLOR,
    ) -> discord.Embed:
        embed = discord.Embed(
            title=title,
            description=description,
            colour=color,
            timestamp=discord.utils.utcnow(),
        )
        embed.set_footer(text="Información proporcionada por el bot")
        return embed

    async def _send_error(
        self,
        interaction: discord.Interaction[Any],
        *,
        description: str = (
            "No se pudo completar la consulta. Inténtalo nuevamente en unos "
            "momentos."
        ),
    ) -> None:
        embed = self._embed("No se pudo completar la solicitud", description, color=ERROR_COLOR)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name="help",
        description="Muestra las categorías y comandos disponibles.",
    )
    async def help(self, interaction: discord.Interaction[Any]) -> None:
        """Muestra la ayuda actual sin duplicar la lógica de otros comandos."""

        embed = self._embed(
            "Centro de ayuda",
            "Estos son los comandos disponibles actualmente. "
            "Usa el menú de comandos slash para ver sus opciones.",
            color=SUCCESS_COLOR,
        )
        embed.add_field(
            name="Utilidad",
            value=(
                "`/help` — muestra esta ayuda.\n"
                "`/ping` — comprueba la conexión y latencia."
            ),
            inline=False,
        )
        embed.add_field(
            name="Información",
            value=(
                "`/botinfo` — muestra información del bot.\n"
                "`/serverinfo` — muestra información del servidor.\n"
                "`/userinfo` — muestra información de un usuario."
            ),
            inline=False,
        )
        embed.add_field(
            name="Administración",
            value=(
                "`/embed` — publica un embed personalizado.\n"
                "`/warn` — registra una advertencia.\n"
                "`/kick` — expulsa a un usuario.\n"
                "`/ban` y `/unban` — gestionan baneos.\n"
                "`/mute` y `/unmute` — gestionan el rol mute.\n"
                "`/clear` — elimina mensajes."
            ),
            inline=False,
        )
        embed.add_field(
            name="Permisos",
            value=(
                "Los comandos de información son de solo lectura. "
                "Las funciones administrativas futuras limitarán su uso "
                "a los permisos necesarios."
            ),
            inline=False,
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name="botinfo",
        description="Muestra información del bot y su estado actual.",
    )
    async def botinfo(self, interaction: discord.Interaction[Any]) -> None:
        try:
            user = self.bot.user
            if user is None:
                await self._send_error(interaction, description="El bot aún está iniciando.")
                return

            embed = self._embed("Información del bot")
            embed.set_thumbnail(url=user.display_avatar.url)
            embed.add_field(name="Nombre", value=user.name, inline=True)
            embed.add_field(name="ID", value=f"`{user.id}`", inline=True)
            embed.add_field(
                name="Versión",
                value=f"`{__version__}`",
                inline=True,
            )
            embed.add_field(
                name="Servidores",
                value=f"{len(self.bot.guilds):,}",
                inline=True,
            )
            embed.add_field(
                name="Usuarios en caché",
                value=f"{len(self.bot.users):,}",
                inline=True,
            )
            embed.add_field(
                name="Latencia",
                value=f"{round(self.bot.latency * 1000)} ms",
                inline=True,
            )
            embed.add_field(
                name="Creado el",
                value=discord.utils.format_dt(user.created_at, style="F"),
                inline=False,
            )
            await interaction.response.send_message(embed=embed)
        except discord.HTTPException:
            logger.exception("No se pudo enviar /botinfo.")
            await self._send_error(interaction)

    @app_commands.command(
        name="serverinfo",
        description="Muestra información del servidor actual.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(view_channel=True)
    @app_commands.checks.has_permissions(view_channel=True)
    async def serverinfo(self, interaction: discord.Interaction[Any]) -> None:
        guild = interaction.guild
        if guild is None:
            await self._send_error(
                interaction,
                description="Este comando solo puede usarse dentro de un servidor.",
            )
            return

        try:
            text_channels = sum(
                isinstance(channel, discord.TextChannel) for channel in guild.channels
            )
            voice_channels = sum(
                isinstance(channel, discord.VoiceChannel) for channel in guild.channels
            )
            categories = sum(
                isinstance(channel, discord.CategoryChannel) for channel in guild.channels
            )
            owner = guild.owner.mention if guild.owner else f"<@{guild.owner_id}>"
            member_count = guild.member_count or 0

            embed = self._embed("Información del servidor")
            if guild.icon is not None:
                embed.set_thumbnail(url=guild.icon.url)
            embed.add_field(name="Nombre", value=guild.name, inline=True)
            embed.add_field(name="ID", value=f"`{guild.id}`", inline=True)
            embed.add_field(name="Propietario", value=owner, inline=True)
            embed.add_field(name="Miembros", value=f"{member_count:,}", inline=True)
            embed.add_field(name="Roles", value=f"{max(len(guild.roles) - 1, 0):,}", inline=True)
            embed.add_field(
                name="Nivel de verificación",
                value=guild.verification_level.name.replace("_", " ").title(),
                inline=True,
            )
            embed.add_field(
                name="Canales",
                value=(
                    f"Texto: {text_channels}\n"
                    f"Voz: {voice_channels}\n"
                    f"Categorías: {categories}"
                ),
                inline=True,
            )
            embed.add_field(
                name="Creado el",
                value=discord.utils.format_dt(guild.created_at, style="F"),
                inline=True,
            )
            embed.add_field(
                name="Boost",
                value=f"Nivel {guild.premium_tier} · {guild.premium_subscription_count or 0} boosts",
                inline=True,
            )
            await interaction.response.send_message(embed=embed)
        except discord.HTTPException:
            logger.exception("No se pudo enviar /serverinfo.")
            await self._send_error(interaction)

    @app_commands.command(
        name="userinfo",
        description="Muestra información de un usuario del servidor.",
    )
    @app_commands.describe(member="Usuario que deseas consultar.")
    @app_commands.guild_only()
    @app_commands.default_permissions(view_channel=True)
    @app_commands.checks.has_permissions(view_channel=True)
    async def userinfo(
        self,
        interaction: discord.Interaction[Any],
        member: discord.Member | None = None,
    ) -> None:
        guild = interaction.guild
        target = member or interaction.user
        if guild is None or not isinstance(target, discord.Member):
            await self._send_error(
                interaction,
                description="Este comando necesita un usuario perteneciente al servidor.",
            )
            return

        try:
            roles = [
                role.mention
                for role in reversed(target.roles)
                if role != guild.default_role
            ]
            roles_text = ", ".join(roles[:10]) or "Sin roles adicionales"
            if len(roles) > 10:
                roles_text += f" y {len(roles) - 10} más"

            embed = self._embed("Información del usuario")
            embed.set_thumbnail(url=target.display_avatar.url)
            embed.add_field(name="Usuario", value=target.mention, inline=True)
            embed.add_field(name="Nombre visible", value=target.display_name, inline=True)
            embed.add_field(name="ID", value=f"`{target.id}`", inline=True)
            embed.add_field(
                name="Cuenta creada",
                value=discord.utils.format_dt(target.created_at, style="F"),
                inline=False,
            )
            embed.add_field(
                name="Se unió al servidor",
                value=(
                    discord.utils.format_dt(target.joined_at, style="F")
                    if target.joined_at
                    else "Información no disponible"
                ),
                inline=False,
            )
            embed.add_field(name="Roles", value=roles_text, inline=False)
            embed.add_field(
                name="Bot",
                value="Sí" if target.bot else "No",
                inline=True,
            )
            await interaction.response.send_message(embed=embed)
        except discord.HTTPException:
            logger.exception("No se pudo enviar /userinfo.")
            await self._send_error(interaction)


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(Information(bot))