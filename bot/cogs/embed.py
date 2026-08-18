"""Comando administrativo para publicar embeds personalizados."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import discord
from discord import app_commands
from discord.ext import commands

from bot.utils.embeds import error_embed, parse_color, success_embed

logger = logging.getLogger("discord_bot.cogs.embed")


class EmbedCommands(commands.Cog):
    """Comandos para crear contenido visual administrable y reutilizable."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _send_private_error(
        self,
        interaction: discord.Interaction[Any],
        description: str,
    ) -> None:
        embed = error_embed("No se pudo crear el embed", description)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name="embed",
        description="Publica un embed personalizado en el canal actual.",
    )
    @app_commands.describe(
        title="Título principal del embed.",
        description="Contenido principal del embed.",
        color="Color hexadecimal, por ejemplo #5865F2.",
        image="URL HTTPS opcional de la imagen.",
        footer="Texto opcional que aparecerá al pie.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def embed(
        self,
        interaction: discord.Interaction[Any],
        title: str,
        description: str,
        color: str = "#5865F2",
        image: str | None = None,
        footer: str | None = None,
    ) -> None:
        """Publica un embed visible para todos los miembros del canal."""

        if len(title) > 256:
            await self._send_private_error(
                interaction,
                "El título no puede superar los 256 caracteres.",
            )
            return
        if len(description) > 4096:
            await self._send_private_error(
                interaction,
                "La descripción no puede superar los 4096 caracteres.",
            )
            return
        if footer is not None and len(footer) > 2048:
            await self._send_private_error(
                interaction,
                "El footer no puede superar los 2048 caracteres.",
            )
            return

        if image is not None:
            parsed_url = urlparse(image.strip())
            if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
                await self._send_private_error(
                    interaction,
                    "La imagen debe ser una URL válida que empiece por `http://` o `https://`.",
                )
                return

        guild = interaction.guild
        bot_member = guild.me if guild is not None else None
        if bot_member is not None and not bot_member.guild_permissions.embed_links:
            await self._send_private_error(
                interaction,
                "Necesito el permiso `Insertar enlaces` para publicar embeds en este canal.",
            )
            return

        try:
            custom_embed = discord.Embed(
                title=title,
                description=description,
                color=parse_color(color),
                timestamp=discord.utils.utcnow(),
            )
            if image is not None:
                custom_embed.set_image(url=image.strip())
            if footer is not None and footer.strip():
                custom_embed.set_footer(text=footer.strip())

            confirmation = success_embed(
                "Embed publicado correctamente",
                f"Publicado por {interaction.user.mention}. "
                "Este mensaje puede reutilizarse como base para anuncios, "
                "bienvenidas y registros.",
            )
            # No es ephemeral: tanto el contenido como la confirmación son
            # visibles públicamente para los miembros del canal.
            await interaction.response.send_message(
                embeds=[custom_embed, confirmation],
            )
        except ValueError as error:
            await self._send_private_error(interaction, str(error))
        except discord.Forbidden:
            logger.exception("Discord rechazó la publicación de /embed.")
            await self._send_private_error(
                interaction,
                "No tengo permisos suficientes para publicar el embed en este canal.",
            )
        except discord.HTTPException:
            logger.exception("Error HTTP al publicar /embed.")
            await self._send_private_error(
                interaction,
                "Discord no pudo publicar el embed. Inténtalo nuevamente.",
            )


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada para la carga automática del Cog."""

    await bot.add_cog(EmbedCommands(bot))