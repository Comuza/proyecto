"""Cliente principal de Discord y carga automática de módulos de comandos."""

from __future__ import annotations

import asyncio
import logging
import pkgutil
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from bot.config import Settings
from bot.storage.guild_config import GuildConfigStore
from bot.storage.polls import PollStore
from bot.storage.reaction_roles import ReactionRoleStore
from bot.storage.warnings import WarningsStore

logger = logging.getLogger("discord_bot.client")

class DiscordBot(commands.Bot):
    """Bot con intents mínimos, comandos slash y reconexión gestionada."""

    def __init__(self, settings: Settings) -> None:
        # `default()` habilita únicamente intents no privilegiados necesarios
        # para el estado básico de servidores y evita advertencias del Gateway.
        intents = discord.Intents.default()
        # Necesarios para Welcome/Leave, baneos y contenido de mensajes
        # editados/eliminados. Deben estar habilitados también en Discord
        # Developer Portal para el bot.
        intents.members = True
        intents.message_content = True
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            reconnect=True,
        )
        self.settings = settings
        self.guild_config = GuildConfigStore()
        self.warnings = WarningsStore()
        self.reaction_roles = ReactionRoleStore()
        self.polls = PollStore()
        self.tree.on_error = self.on_app_command_error

    async def setup_hook(self) -> None:
        await self._load_cogs()
        try:
            await asyncio.wait_for(self._sync_commands(), timeout=30)
        except TimeoutError:
            logger.error(
                "La sincronización de comandos superó el tiempo límite. "
                "El bot continuará conectado y se reintentará en el próximo arranque."
            )
        except discord.HTTPException:
            logger.exception(
                "Discord no permitió sincronizar los comandos. "
                "El bot continuará conectado."
            )

    async def _load_cogs(self) -> None:
        """Carga cada Cog de bot/cogs sin editar el núcleo al agregar comandos."""

        import bot.cogs as cogs_package

        module_names = sorted(
            module.name
            for module in pkgutil.iter_modules(
                cogs_package.__path__,
                prefix=f"{cogs_package.__name__}.",
            )
            if not module.name.rsplit(".", maxsplit=1)[-1].startswith("_")
        )

        for module_name in module_names:
            await self.load_extension(module_name)
            logger.info("Módulo de comandos cargado: %s", module_name)

    async def _sync_commands(self) -> None:
        """Sincroniza comandos slash con el servidor o globalmente."""

        if self.settings.discord_guild_id is not None:
            guild = discord.Object(id=self.settings.discord_guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info(
                "Comandos slash sincronizados en el servidor %s: %d",
                self.settings.discord_guild_id,
                len(synced),
            )
            return

        synced = await self.tree.sync()
        logger.info("Comandos slash globales sincronizados: %d", len(synced))

    async def on_ready(self) -> None:
        if self.user is not None:
            logger.info(
                "Bot conectado como %s (ID: %s)",
                self.user,
                self.user.id,
            )

    async def on_resumed(self) -> None:
        logger.info("Sesión de Discord reanudada correctamente.")

    async def on_disconnect(self) -> None:
        logger.warning(
            "Conexión con Discord perdida. discord.py intentará reconectar "
            "automáticamente."
        )

    async def on_command_error(
        self,
        context: commands.Context[DiscordBot],
        exception: commands.CommandError,
    ) -> None:
        logger.error(
            "Error en un comando de prefijo no controlado en %s: %s",
            context.command,
            exception,
            exc_info=exception,
        )

    async def on_app_command_error(
        self,
        interaction: discord.Interaction[Any],
        error: app_commands.AppCommandError,
    ) -> None:
        """Responde en español sin exponer detalles internos al usuario."""

        logger.error(
            "Error en comando slash (usuario=%s, comando=%s): %s",
            interaction.user,
            interaction.command,
            error,
            exc_info=error,
        )
        if isinstance(error, app_commands.errors.MissingPermissions):
            message = "No tienes los permisos necesarios para usar este comando."
        elif isinstance(error, app_commands.errors.NoPrivateMessage):
            message = "Este comando solo puede utilizarse dentro de un servidor."
        elif isinstance(error, app_commands.errors.CheckFailure):
            message = "No cumples las condiciones necesarias para usar este comando."
        else:
            message = (
                "Ocurrió un error al ejecutar este comando. "
                "El equipo ya fue notificado."
            )
        embed = discord.Embed(
            title="No se pudo ejecutar el comando",
            description=message,
            colour=discord.Colour.from_rgb(231, 76, 60),
            timestamp=discord.utils.utcnow(),
        )
        embed.set_footer(text="Inténtalo nuevamente más tarde")
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            logger.exception("No se pudo enviar el mensaje de error al usuario.")

    async def on_error(self, event_method: str, *args: Any, **kwargs: Any) -> None:
        logger.exception("Error no controlado en el evento de Discord: %s", event_method)