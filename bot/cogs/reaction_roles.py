"""Sistema de reaction roles con botones modernos y persistencia."""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.storage.reaction_roles import ReactionRoleEntry, ReactionRoleStore
from bot.utils.embeds import build_embed, error_embed, success_embed, warning_embed
from bot.utils.logging import send_log

logger = logging.getLogger("discord_bot.cogs.reaction_roles")


class ReactionRoleButton(discord.ui.Button["ReactionRoleView"]):
    """Botón persistente que asigna/quita un rol."""

    def __init__(self, role_id: int, emoji: str, label: str) -> None:
        super().__init__(
            emoji=emoji,
            label=label,
            custom_id=f"rr_{role_id}",
            style=discord.ButtonStyle.secondary,
        )
        self.role_id = role_id

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        member = interaction.user
        if not isinstance(member, discord.Member):
            await interaction.response.send_message(
                embed=error_embed("Solo puedes usar esto dentro de un servidor."),
                ephemeral=True,
            )
            return

        guild = member.guild
        role = guild.get_role(self.role_id)
        if role is None:
            await interaction.response.send_message(
                embed=error_embed("Este rol ya no existe."),
                ephemeral=True,
            )
            return

        if member.top_role >= role and not member.guild_permissions.administrator:
            await interaction.response.send_message(
                embed=error_embed("No puedes asignarte un rol igual o superior al tuyo."),
                ephemeral=True,
            )
            return

        try:
            if role in member.roles:
                await member.remove_roles(role, reason="Reaction role (toggle off)")
                await interaction.response.send_message(
                    embed=success_embed(f"Se te quitó el rol {role.mention}."),
                    ephemeral=True,
                )
            else:
                await member.add_roles(role, reason="Reaction role (toggle on)")
                await interaction.response.send_message(
                    embed=success_embed(f"Se te asignó el rol {role.mention}."),
                    ephemeral=True,
                )
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=error_embed("No tengo permisos para gestionar este rol."),
                ephemeral=True,
            )
        except discord.HTTPException as exc:
            logger.error("Error al gestionar reaction role: %s", exc)
            await interaction.response.send_message(
                embed=error_embed("Ocurrió un error al procesar tu solicitud."),
                ephemeral=True,
            )


class ReactionRoleView(discord.ui.View):
    """Vista persistente con botones de reaction roles."""

    def __init__(self, entries: list[ReactionRoleEntry]) -> None:
        super().__init__(timeout=None)
        for entry in entries:
            self.add_item(ReactionRoleButton(entry.role_id, entry.emoji, entry.label))


class ReactionRoles(commands.Cog):
    """Gestiona mensajes con botones para asignar roles."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store: ReactionRoleStore = bot.reaction_roles

    async def cog_load(self) -> None:
        await self._rebuild_views()

    async def _rebuild_views(self) -> None:
        self.store.rebuild_message_map()
        count = 0
        for configs in self.store._configs.values():
            for config in configs:
                if config.message_id and config.entries:
                    view = ReactionRoleView(list(config.entries))
                    self.bot.add_view(view)
                    count += 1
        if count:
            logger.info("Reconstruidas vistas de reaction roles: %d mensajes.", count)

    def _bot_can_manage(self, guild: discord.Guild) -> bool:
        me = guild.me
        return me is not None and me.guild_permissions.manage_roles

    @app_commands.command(
        name="roles",
        description="Crea un mensaje con botones para asignar roles.",
    )
    @app_commands.describe(
        titulo="Título del mensaje de roles.",
        emoji1="Emoji para el primer rol.",
        rol1="Primer rol asignable.",
        emoji2="Emoji para el segundo rol.",
        rol2="Segundo rol asignable.",
        emoji3="Emoji para el tercer rol.",
        rol3="Tercer rol asignable.",
        emoji4="Emoji para el cuarto rol.",
        rol4="Cuarto rol asignable.",
        emoji5="Emoji para el quinto rol.",
        rol5="Quinto rol asignable.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def roles_command(
        self,
        interaction: discord.Interaction,
        titulo: str,
        emoji1: str | None = None,
        rol1: discord.Role | None = None,
        emoji2: str | None = None,
        rol2: discord.Role | None = None,
        emoji3: str | None = None,
        rol3: discord.Role | None = None,
        emoji4: str | None = None,
        rol4: discord.Role | None = None,
        emoji5: str | None = None,
        rol5: discord.Role | None = None,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        if not self._bot_can_manage(guild):
            await interaction.response.send_message(
                embed=error_embed("Necesito permisos para gestionar roles."),
                ephemeral=True,
            )
            return

        pairs = [
            (e, r)
            for e, r in [
                (emoji1, rol1),
                (emoji2, rol2),
                (emoji3, rol3),
                (emoji4, rol4),
                (emoji5, rol5),
            ]
            if e and r
        ]
        if len(pairs) < 2:
            await interaction.response.send_message(
                embed=warning_embed("Debes indicar al menos 2 pares de emoji y rol."),
                ephemeral=True,
            )
            return

        entries: list[ReactionRoleEntry] = []
        seen_emojis: set[str] = set()
        seen_roles: set[int] = set()
        for emoji, role in pairs:
            if role.id in seen_roles:
                await interaction.response.send_message(
                    embed=error_embed(f"El rol {role.mention} está duplicado."),
                    ephemeral=True,
                )
                return
            if emoji in seen_emojis:
                await interaction.response.send_message(
                    embed=error_embed(f"El emoji `{emoji}` está duplicado."),
                    ephemeral=True,
                )
                return
            if role.managed:
                await interaction.response.send_message(
                    embed=error_embed(f"El rol {role.mention} es gestionado por una integración."),
                    ephemeral=True,
                )
                return
            if guild.me and role >= guild.me.top_role and not guild.me.guild_permissions.administrator:
                await interaction.response.send_message(
                    embed=error_embed(
                        f"El rol {role.mention} es igual o superior a mi rol más alto."
                    ),
                    ephemeral=True,
                )
                return
            entries.append(ReactionRoleEntry(emoji=emoji, role_id=role.id, label=role.name))
            seen_emojis.add(emoji)
            seen_roles.add(role.id)

        description = "\n".join(f"{e.emoji} — {e.label}" for e in entries)
        embed = build_embed(titulo, description=description, color=discord.Colour.blurple())
        view = ReactionRoleView(entries)

        await interaction.response.send_message(embed=embed, view=view)
        msg = await interaction.original_response()

        await self.store.add(
            guild_id=guild.id,
            message_id=msg.id,
            channel_id=guild.id,
            created_by=interaction.user.id,
            title=titulo,
            entries=entries,
        )
        await send_log(
            self.bot,
            guild,
            "Reaction roles creados",
            description=f"**{titulo}**\nRoles: {', '.join(e.label for e in entries)}",
        )

    @app_commands.command(
        name="roles_remove",
        description="Elimina un mensaje de reaction roles.",
    )
    @app_commands.describe(message_id="ID del mensaje de reaction roles.")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def roles_remove_command(
        self,
        interaction: discord.Interaction,
        message_id: str,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        try:
            mid = int(message_id)
        except ValueError:
            await interaction.response.send_message(
                embed=error_embed("El ID del mensaje debe ser un número."),
                ephemeral=True,
            )
            return

        config = self.store.get_for_message(mid)
        if config is None or config.guild_id != guild.id:
            await interaction.response.send_message(
                embed=warning_embed("No se encontró esa configuración de reaction roles."),
                ephemeral=True,
            )
            return

        removed = await self.store.remove(guild.id, mid)
        if removed:
            await interaction.response.send_message(
                embed=success_embed("Reaction roles eliminados correctamente."),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                embed=error_embed("No se pudo eliminar la configuración."),
                ephemeral=True,
            )

    @app_commands.command(
        name="roles_list",
        description="Muestra todos los reaction roles configurados.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def roles_list_command(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        configs = self.store.get_all(guild.id)
        if not configs:
            await interaction.response.send_message(
                embed=warning_embed("No hay reaction roles configurados."),
                ephemeral=True,
            )
            return
        lines = []
        for config in configs:
            status = "✅ Activo" if not config.closed else "❌ Eliminado"
            roles_text = ", ".join(f"{e.emoji} → <@&{e.role_id}>" for e in config.entries)
            lines.append(
                f"**{config.title}**\n"
                f"Mensaje: `{config.message_id}`\n"
                f"Roles: {roles_text}\n"
                f"Estado: {status}"
            )
        embed = build_embed(
            "Reaction Roles",
            description="\n\n".join(lines),
            color=discord.Colour.blurple(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ReactionRoles(bot))