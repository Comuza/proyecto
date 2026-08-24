"""Sistema de autoroles: asigna un rol automáticamente a nuevos miembros."""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.utils.embeds import build_embed, error_embed, success_embed, warning_embed
from bot.utils.logging import send_log
from bot.utils.safe import safe_listener

logger = logging.getLogger("discord_bot.cogs.autorole")


class Autorole(commands.Cog):
    """Gestiona la asignación automática de roles al entrar un miembro."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.guild_config = bot.guild_config

    async def _get_role(
        self, guild: discord.Guild, role_id: int | None
    ) -> discord.Role | None:
        if role_id is None:
            return None
        role = guild.get_role(role_id)
        if role is None:
            logger.warning(
                "El rol autorole %s no existe en el servidor %s. Limpiando config.",
                role_id,
                guild.id,
            )
            await self.guild_config.update(guild.id, autorole_role_id=None)
            return None
        return role

    def _bot_can_assign(self, guild: discord.Guild, role: discord.Role) -> bool:
        me = guild.me
        if me is None:
            return False
        return me.top_role > role

    @app_commands.command(name="autorole", description="Configura el sistema de autoroles.")
    @app_commands.describe(
        accion="Acción a realizar: set, remove o info.",
        rol="Rol a asignar automáticamente (solo para 'set').",
    )
    @app_commands.choices(
        accion=[
            app_commands.Choice(name="set — Asignar un rol automático", value="set"),
            app_commands.Choice(name="remove — Desactivar el autorol", value="remove"),
            app_commands.Choice(name="info — Ver la configuración actual", value="info"),
        ]
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def autorole_command(
        self,
        interaction: discord.Interaction,
        accion: app_commands.Choice[str],
        rol: discord.Role | None = None,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        config = self.guild_config.get(guild.id)

        if accion.value == "set":
            await self._handle_set(interaction, guild, config, rol)
        elif accion.value == "remove":
            await self._handle_remove(interaction, guild, config)
        else:
            await self._handle_info(interaction, guild, config)

    async def _handle_set(
        self,
        interaction: discord.Interaction,
        guild: discord.Guild,
        config: object,
        role: discord.Role | None,
    ) -> None:
        if role is None:
            await interaction.response.send_message(
                embed=warning_embed("Debes indicar un rol válido."),
                ephemeral=True,
            )
            return
        if not self._bot_can_assign(guild, role):
            await interaction.response.send_message(
                embed=error_embed(
                    "El bot no puede asignar este rol porque está por encima o igual a su propio rol."
                ),
                ephemeral=True,
            )
            return
        if role.managed:
            await interaction.response.send_message(
                embed=error_embed("No se pueden asignar roles gestionados por integraciones."),
                ephemeral=True,
            )
            return

        await self.guild_config.update(
            guild.id, autorole_role_id=role.id, autorole_enabled=True
        )
        await interaction.response.send_message(
            embed=success_embed(
                f"El rol {role.mention} se asignará automáticamente a nuevos miembros."
            ),
            ephemeral=True,
        )
        await send_log(
            self.bot,
            guild,
            "Autorol configurado",
            description=f"Rol: {role.mention}\nActivo: Sí",
        )

    async def _handle_remove(
        self,
        interaction: discord.Interaction,
        guild: discord.Guild,
        config: object,
    ) -> None:
        if not config.autorole_enabled and config.autorole_role_id is None:
            await interaction.response.send_message(
                embed=warning_embed("El sistema de autoroles no está configurado."),
                ephemeral=True,
            )
            return
        await self.guild_config.update(
            guild.id, autorole_role_id=None, autorole_enabled=False
        )
        await interaction.response.send_message(
            embed=success_embed("El sistema de autoroles ha sido desactivado."),
            ephemeral=True,
        )
        await send_log(
            self.bot, guild, "Autorol desactivado", description="Se desactivó el sistema de autoroles."
        )

    async def _handle_info(
        self,
        interaction: discord.Interaction,
        guild: discord.Guild,
        config: object,
    ) -> None:
        if config.autorole_role_id is None:
            embed = warning_embed("El sistema de autoroles no está configurado.")
        else:
            role = await self._get_role(guild, config.autorole_role_id)
            if role is None:
                embed = error_embed(
                    "El rol configurado ya no existe. Usa `/autorole remove` para limpiar."
                )
            else:
                embed = build_embed(
                    "Configuración de Autoroles",
                    description=(
                        f"**Rol:** {role.mention}\n"
                        f"**Activo:** {'Sí' if config.autorole_enabled else 'No'}"
                    ),
                    color=discord.Colour.blurple(),
                )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @commands.Cog.listener()
    @safe_listener
    async def on_member_join(self, member: discord.Member) -> None:
        config = self.guild_config.get(member.guild.id)
        if not config.autorole_enabled or config.autorole_role_id is None:
            return
        role = await self._get_role(member.guild, config.autorole_role_id)
        if role is None:
            return
        if not self._bot_can_assign(member.guild, role):
            logger.warning(
                "El bot no puede asignar el autorol %s en %s (jerarquía).",
                role.id,
                member.guild.id,
            )
            return
        try:
            await member.add_roles(role, reason="Autorol automático")
            logger.info(
                "Autorol %s asignado a %s en %s.",
                role.id,
                member.id,
                member.guild.id,
            )
        except discord.Forbidden:
            logger.warning(
                "Permiso denegado al asignar autorol %s a %s en %s.",
                role.id,
                member.id,
                member.guild.id,
            )
        except discord.HTTPException as exc:
            logger.error(
                "Error al asignar autorol %s a %s: %s",
                role.id,
                member.id,
                exc,
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Autorole(bot))