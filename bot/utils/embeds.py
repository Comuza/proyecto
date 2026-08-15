"""Constructores y validaciones reutilizables para embeds del bot."""

from __future__ import annotations

import discord

PRIMARY_COLOR = discord.Colour.from_rgb(88, 101, 242)
SUCCESS_COLOR = discord.Colour.from_rgb(46, 204, 113)
ERROR_COLOR = discord.Colour.from_rgb(231, 76, 60)


def parse_color(value: str) -> discord.Colour:
    """Convierte colores hexadecimales como `#5865F2` a discord.Colour."""

    normalized = value.strip().lower()
    if normalized.startswith("#"):
        normalized = normalized[1:]
    elif normalized.startswith("0x"):
        normalized = normalized[2:]

    if len(normalized) == 3:
        normalized = "".join(character * 2 for character in normalized)

    if len(normalized) != 6 or any(character not in "0123456789abcdef" for character in normalized):
        raise ValueError(
            "El color debe estar en formato hexadecimal, por ejemplo `#5865F2`."
        )

    return discord.Colour(int(normalized, 16))


def error_embed(description: str) -> discord.Embed:
    """Crea un mensaje de error consistente para respuestas privadas."""

    embed = discord.Embed(
        title="No se pudo crear el embed",
        description=description,
        colour=ERROR_COLOR,
        timestamp=discord.utils.utcnow(),
    )
    embed.set_footer(text="Revisa los datos e inténtalo nuevamente")
    return embed


def confirmation_embed(description: str) -> discord.Embed:
    """Crea una confirmación pública consistente."""

    embed = discord.Embed(
        title="Embed publicado correctamente",
        description=description,
        colour=SUCCESS_COLOR,
        timestamp=discord.utils.utcnow(),
    )
    embed.set_footer(text="Sistema profesional de embeds")
    return embed