"""Tests de construcción de embeds y configuración del proceso."""

import pytest

from bot.config import ConfigurationError, Settings
from bot.utils.embeds import (
    ERROR_COLOR,
    PRIMARY_COLOR,
    SUCCESS_COLOR,
    build_embed,
    error_embed,
    parse_color,
    success_embed,
)


def test_parse_color_normaliza_formatos():
    assert parse_color("#5865F2").value == 0x5865F2
    assert parse_color("5865F2").value == 0x5865F2
    assert parse_color("0x5865F2").value == 0x5865F2
    assert parse_color("abc").value == 0xAABBCC


def test_parse_color_rechaza_invalidos():
    with pytest.raises(ValueError):
        parse_color("zzz")
    with pytest.raises(ValueError):
        parse_color("#12")


def test_build_embed_con_footer():
    embed = build_embed("Título", "Descripción", color=SUCCESS_COLOR, footer="Pie")
    assert embed.title == "Título"
    assert embed.description == "Descripción"
    assert embed.colour.value == SUCCESS_COLOR.value
    assert embed.footer.text == "Pie"


def test_colores_consistentes():
    assert ERROR_COLOR.value == 0xE74C3C
    assert PRIMARY_COLOR.value == 0x5865F2
    assert success_embed("t").colour == SUCCESS_COLOR
    assert error_embed("t").colour == ERROR_COLOR


def test_settings_requiere_token(monkeypatch):
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    with pytest.raises(ConfigurationError):
        Settings.from_environment()


def test_settings_lee_variables(monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "abc")
    monkeypatch.setenv("DISCORD_GUILD_ID", "123")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    settings = Settings.from_environment()
    assert settings.discord_token == "abc"
    assert settings.discord_guild_id == 123
    assert settings.log_level == "DEBUG"
    assert not hasattr(settings, "mute_role_id")
    assert not hasattr(settings, "welcome_channel_id")