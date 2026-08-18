# =============== #
# Myko + Fernando # ============================== #
# Colaboración en el desarrollo del bot de Discord #
# ================================================ #

"""Arranque del bot con validación, reconexión y apagado limpio."""

from __future__ import annotations

import asyncio
import logging
import signal

import discord

from bot.client import DiscordBot
from bot.config import ConfigurationError, Settings
from bot.logging_config import configure_logging

logger = logging.getLogger("discord_bot.main")


async def run_forever(settings: Settings) -> None:
    """
    Mantiene el bot activo reintentando ante caídas inesperadas.
    Incluye apagado controlado mediante señales y reinicio del retraso tras una sesión estable.
    """

    # ------------------------------------------------------------------
    # 1. Evento de parada y gestor de señales
    # ------------------------------------------------------------------

    stop_event = asyncio.Event()

    # Se hace referencia al bot actualmente en ejecución.
    current_bot: DiscordBot | None = None

    def request_shutdown() -> None:
        """
        Callback síncrono llamado por el bucle de eventos al recibir una señal.
        - Activa el evento de parada.
        - Programa el cierre del bot actual si aún está abierto.
        """
        logger.info("Señal de terminación recibida. Preparando apagado...")
        stop_event.set()
        if current_bot is not None and not current_bot.is_closed():
            asyncio.create_task(current_bot.close())

    # Registramos los manejadores de señales en el bucle de eventos actual.
    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, request_shutdown)
        except (NotImplementedError, RuntimeError, ValueError):
            logger.debug("Señal %s no soportada en esta plataforma.", sig_name)

    # ------------------------------------------------------------------
    # 2. Bucle principal de reconexión
    # ------------------------------------------------------------------
    retry_delay = settings.reconnect_initial_delay
    while not stop_event.is_set():
        bot = DiscordBot(settings)
        current_bot = bot

        try:
            logger.info("Iniciando conexión con Discord.")
            # `bot.start()` es bloqueante hasta que el bot se detiene.
            await bot.start(settings.discord_token, reconnect=True)

            # Si `start()` retorna sin lanzar excepción, significa que la sesión
            # terminó de forma normal (cierre limpio). Reiniciamos el retraso.
            logger.warning("La sesión terminó; se intentará iniciar de nuevo.")
            retry_delay = settings.reconnect_initial_delay

        except discord.LoginFailure:
            # Token inválido: error fatal, no tiene sentido reintentar.
            logger.critical(
                "Discord rechazó el token. Revisa el secreto DISCORD_TOKEN."
            )
            raise

        except discord.PrivilegedIntentsRequired:
            # Configuración de intents incorrecta: error fatal.
            logger.critical(
                "Discord exige intents privilegiados que no están habilitados."
            )
            raise

        except asyncio.CancelledError:
            # La tarea fue cancelada (p. ej. por asyncio.run al recibir Ctrl+C).
            # Se relanza para que el cierre sea gestionado por el `finally`.
            raise

        except discord.HTTPException as exc:
            # ------------------------------------------------------------------
            # 3. Manejo diferenciado de errores HTTP
            # ------------------------------------------------------------------

            # Otros (400, 401, 403) son permanentes y no deben reintentarse.
            if exc.status in (429, 500, 502, 503, 504):
                logger.warning(
                    "Error temporal de Discord (HTTP %s). Reintentando en %.1f segundos.",
                    exc.status,
                    retry_delay,
                )
            else:
                # Error HTTP permanente: lo registramos y salimos.
                logger.exception(
                    "Error HTTP no recuperable (%s). Deteniendo el bot.",
                    exc.status,
                )
                raise

        except Exception:
            # Si se solicitamos la parada mientras el bot estaba arrancando,
            # no queremos reintentar; simplemente salimos del bucle y asi evitamos todo.
            if stop_event.is_set():
                logger.info("Detención solicitada durante un fallo. Saliendo...")
                break

            # Error inesperado: se reintentará con backoff exponencial.
            logger.exception(
                "Fallo inesperado del bot. Se reintentará en %.1f segundos.",
                retry_delay,
            )

        finally:
            # ------------------------------------------------------------------
            # 4. Cierre seguro del bot
            # ------------------------------------------------------------------

            # Garantizamos que el bot quede cerrado pase lo que pase.
            if not bot.is_closed():
                await bot.close()
            current_bot = None  # Ya no hay bot activo.

        # Si durante el manejo de la excepción se activó la parada, salimos.
        if stop_event.is_set():
            break

        # ------------------------------------------------------------------
        # 5. Backoff exponencial
        # ------------------------------------------------------------------

        # Espera antes de reintentar. El retraso se incrementa hasta un máximo.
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
    except (discord.LoginFailure, discord.PrivilegedIntentsRequired) as error:
        # Errores fatales que ya fueron registrados; salimos sin traceback.
        logging.getLogger("discord_bot.main").error("Error fatal: %s", error)
        raise SystemExit(1) from error


# ----------------------------------------------------------------------
# 6. Punto de entrada estándar
# ----------------------------------------------------------------------

# Permite ejecutar el script directamente con `python main.py`.
if __name__ == "__main__":
    main()
