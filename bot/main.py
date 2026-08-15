"""Arranque del bot con validación, reconexión y apagado limpio."""

from __future__ import annotations

import asyncio
import logging

import discord

from bot.client import DiscordBot
from bot.config import ConfigurationError, Settings
from bot.logging_config import configure_logging

logger = logging.getLogger("discord_bot.main")


async def run_forever(settings: Settings) -> None:
    """Mantiene el proceso disponible ante caídas inesperadas de conexión."""

    retry_delay = settings.reconnect_initial_delay
    while True:
        bot = DiscordBot(settings)
        try:
            logger.info("Iniciando conexión con Discord.")
            await bot.start(settings.discord_token, reconnect=True)
            logger.warning("La sesión terminó; se intentará iniciar de nuevo.")
        except discord.LoginFailure:
            logger.critical(
                "Discord rechazó el token. Revisa el secreto DISCORD_TOKEN."
            )
            raise
        except (discord.PrivilegedIntentsRequired, discord.HTTPException):
            logger.exception(
                "Discord rechazó la conexión o la configuración de intents."
            )
            raise
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Fallo inesperado del bot. Se reintentará en %.1f segundos.",
                retry_delay,
            )
        finally:
            if not bot.is_closed():
                await bot.close()

        await asyncio.sleep(retry_delay)
        retry_delay = min(retry_delay * 2, settings.reconnect_max_delay)


def main() -> None:
    """Punto de entrada síncrono para Replit, Render y ejecución local."""

    try:
        settings = Settings.from_environment()
        configure_logging(settings.log_level)
        asyncio.run(run_forever(settings))
    except ConfigurationError as error:
        logging.basicConfig(level=logging.ERROR)
        logging.getLogger("discord_bot.main").critical("%s", error)
        raise SystemExit(1) from error
    except KeyboardInterrupt:
        logging.getLogger("discord_bot.main").info("Bot detenido por el usuario.")