"""Constructores reutilizables para una UX consistente en todos los embeds."""

from __future__ import annotations

import discord

PRIMARY_COLOR = discord.Colour.from_rgb(88, 101, 242)
SUCCESS_COLOR = discord.Colour.from_rgb(46, 204, 113)
ERROR_COLOR = discord.Colour.from_rgb(231, 76, 60)
WARNING_COLOR = discord.Colour.from_rgb(241, 196, 15)
INFO_COLOR = discord.Colour.from_rgb(52, 152, 219)
MODERATION_COLOR = ERROR_COLOR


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


def build_embed(
    title: str,
    description: str | None = None,
    *,
    color: discord.Colour = PRIMARY_COLOR,
    footer: str | None = None,
) -> discord.Embed:
    """Crea un embed estándar con timestamp y footer opcional."""
    embed = discord.Embed(
        title=title,
        description=description,
        colour=color,
        timestamp=discord.utils.utcnow(),
    )
    if footer:
        embed.set_footer(text=footer)
    return embed


def info_embed(
    title: str,
    description: str | None = None,
    *,
    footer: str | None = None,
) -> discord.Embed:
    return build_embed(title, description, color=INFO_COLOR, footer=footer)


def success_embed(
    title: str,
    description: str | None = None,
    *,
    footer: str | None = None,
) -> discord.Embed:
    return build_embed(title, description, color=SUCCESS_COLOR, footer=footer)


def warning_embed(
    title: str,
    description: str | None = None,
    *,
    footer: str | None = None,
) -> discord.Embed:
    return build_embed(title, description, color=WARNING_COLOR, footer=footer)


def error_embed(
    title: str,
    description: str | None = None,
    *,
    footer: str | None = None,
) -> discord.Embed:
    return build_embed(title, description, color=ERROR_COLOR, footer=footer)