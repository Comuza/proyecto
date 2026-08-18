"""Tests de arranque: carga de cogs, comandos y registro en el árbol."""

import pytest

from bot.client import DiscordBot
from bot.config import Settings


@pytest.mark.asyncio
async def test_todos_los_cogs_se_cargan():
    bot = DiscordBot(Settings(discord_token="x", discord_guild_id=None, log_level="INFO"))
    await bot._load_cogs()
    expected = {
        "EmbedCommands",
        "Health",
        "Information",
        "Moderation",
        "Security",
        "ServerConfig",
        "ServerEvents",
        "Setup",
    }
    assert expected.issubset(set(bot.cogs))


@pytest.mark.asyncio
async def test_comandos_clave_registrados():
    bot = DiscordBot(Settings(discord_token="x", discord_guild_id=None, log_level="INFO"))
    await bot._load_cogs()
    names = {command.name for command in bot.tree.get_commands()}
    assert names >= {
        "help",
        "ping",
        "setup",
        "welcome",
        "leave",
        "logs",
        "config",
        "security",
        "warn",
        "warnings",
        "clearwarnings",
        "timeout",
        "slowmode",
    }


@pytest.mark.asyncio
async def test_grupo_security_tiene_subcomandos():
    bot = DiscordBot(Settings(discord_token="x", discord_guild_id=None, log_level="INFO"))
    await bot._load_cogs()
    security = next(
        command for command in bot.tree.get_commands() if command.name == "security"
    )
    subs = {sub.name for sub in security.commands}
    assert subs >= {"status", "automod", "words", "spam", "mentions", "links", "anti_raid"}


@pytest.mark.asyncio
async def test_grupo_config_tiene_subcomandos():
    bot = DiscordBot(Settings(discord_token="x", discord_guild_id=None, log_level="INFO"))
    await bot._load_cogs()
    config = next(command for command in bot.tree.get_commands() if command.name == "config")
    subs = {sub.name for sub in config.commands}
    assert subs >= {"system", "mute_role", "welcome_message", "leave_message", "clear_channel"}