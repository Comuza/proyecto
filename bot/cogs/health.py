"""Comandos básicos para comprobar que el bot está operativo."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands


class Health(commands.Cog):
    """Comandos de salud y conectividad."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="ping",
        description="Comprueba la conexión y latencia del bot.",
    )
    async def ping(self, interaction: discord.Interaction[commands.Bot]) -> None:
        latency_ms = round(self.bot.latency * 1000)
        await interaction.response.send_message(
            f"Conexión activa. Latencia: {latency_ms} ms.",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    """Punto de entrada requerido por discord.py para cargar el Cog."""

    await bot.add_cog(Health(bot))