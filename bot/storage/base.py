"""Base de almacenamiento JSON atómico compartida por los stores del bot."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from pathlib import Path

logger = logging.getLogger("discord_bot.storage")


def default_data_dir() -> Path:
    """Directorio de datos, sobrescribible con BOT_DATA_DIR.

    Se resuelve respecto al paquete y no al directorio de trabajo para que el
    bot funcione desde cualquier cwd (Replit, Render, systemd, local).
    """
    override = os.getenv("BOT_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return Path(__file__).resolve().parent.parent / "data"


class AtomicJsonStore:
    """Persistencia JSON con escritura atómica y lock por proceso.

    El contenido crudo vive en ``self._data`` (dict de dicts). Los subtipos
    lo interpretan con su propio modelo de datos.
    """

    def __init__(self, filename: str) -> None:
        self.path = default_data_dir() / filename
        self._data: dict[str, object] = {}
        self._lock = asyncio.Lock()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.exception(
                "No se pudo leer %s. Se iniciará con datos vacíos.",
                self.path,
            )
            return
        if not isinstance(raw, dict):
            logger.error("El archivo %s no contiene un objeto JSON.", self.path)
            return
        self._data = raw

    async def _save(self) -> None:
        await asyncio.to_thread(self._save_sync)

    def _save_sync(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = temporary.name
                json.dump(self._data, temporary, ensure_ascii=False, indent=2)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, self.path)
        except OSError:
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    logger.exception(
                        "No se pudo limpiar el archivo temporal %s.",
                        self.path,
                    )
            raise