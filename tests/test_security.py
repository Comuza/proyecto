"""Tests de detección de AutoMod, anti-spam, anti-raid y aislamiento."""

from types import SimpleNamespace

import pytest

from bot.client import DiscordBot
from bot.cogs.security import Security
from bot.config import Settings


class FakePerms:
    administrator = manage_guild = manage_messages = ban_members = kick_members = False
    manage_roles = moderate_members = False
    view_channel = send_messages = embed_links = True


class FakeMember:
    bot = False
    webhook_id = None
    id = 777
    name = "spammer"
    display_name = "spammer"

    def __init__(self, guild: "FakeGuild") -> None:
        self.guild = guild
        self.guild_permissions = FakePerms()

    async def send(self, *args, **kwargs) -> None:
        return None


class FakeGuild:
    id = 5000
    name = "GuildTest"

    def __init__(self) -> None:
        self.me = SimpleNamespace(guild_permissions=FakePerms())


class FakeChannel:
    def __init__(self, guild: FakeGuild) -> None:
        self.guild = guild

    @property
    def mention(self) -> str:
        return "#general"


class FakeMessage:
    author = None
    webhook_id = None
    content = ""

    def __init__(
        self,
        guild: FakeGuild,
        member: FakeMember,
        content: str = "",
        mentions: list[int] | None = None,
    ) -> None:
        self.guild = guild
        self.author = member
        self.content = content
        self.mentions = mentions or []
        self.channel = FakeChannel(guild)

    async def delete(self) -> None:
        raise AssertionError("delete no debería llamarse sin manage_messages")


def make_bot() -> DiscordBot:
    settings = Settings(discord_token="x", discord_guild_id=None, log_level="INFO")
    return DiscordBot(settings)


async def configure_automod(bot: DiscordBot, guild_id: int = 5000) -> None:
    await bot.guild_config.update(
        guild_id,
        automod_enabled=True,
        automod_banned_words=["spamword"],
        automod_spam_threshold=3,
        automod_spam_window=10,
        automod_max_mentions=2,
        automod_block_links=True,
    )


@pytest.mark.asyncio
async def test_palabra_prohibida():
    bot = make_bot()
    security = Security(bot)
    guild = FakeGuild()
    await configure_automod(bot)
    member = FakeMember(guild)

    await security.on_message(FakeMessage(guild, member, content="contiene spamword aqui"))
    assert len(bot.warnings.list_for(guild.id, member.id)) == 1


@pytest.mark.asyncio
async def test_enlace_bloqueado():
    bot = make_bot()
    security = Security(bot)
    guild = FakeGuild()
    await configure_automod(bot)
    member = FakeMember(guild)

    await security.on_message(FakeMessage(guild, member, content="mira https://evil.example.com"))
    assert len(bot.warnings.list_for(guild.id, member.id)) == 1


@pytest.mark.asyncio
async def test_demasiadas_menciones():
    bot = make_bot()
    security = Security(bot)
    guild = FakeGuild()
    await configure_automod(bot)
    member = FakeMember(guild)

    await security.on_message(FakeMessage(guild, member, content="hola", mentions=[1, 2, 3]))
    assert len(bot.warnings.list_for(guild.id, member.id)) == 1


@pytest.mark.asyncio
async def test_deteccion_de_spam_por_ventana():
    bot = make_bot()
    security = Security(bot)
    guild = FakeGuild()
    await configure_automod(bot)
    member = FakeMember(guild)

    for i in range(3):
        await security.on_message(FakeMessage(guild, member, content=f"normal {i}"))
    assert len(bot.warnings.list_for(guild.id, member.id)) == 1


@pytest.mark.asyncio
async def test_staff_exento_de_automod():
    bot = make_bot()
    security = Security(bot)
    guild = FakeGuild()
    await configure_automod(bot)
    staff = FakeMember(guild)
    staff.guild_permissions.manage_messages = True

    await security.on_message(FakeMessage(guild, staff, content="spamword staff"))
    assert bot.warnings.list_for(guild.id, staff.id) == []


@pytest.mark.asyncio
async def test_guild_sin_automod_no_penaliza():
    bot = make_bot()
    security = Security(bot)
    guild = FakeGuild()
    guild.id = 6000
    member = FakeMember(guild)

    await security.on_message(FakeMessage(guild, member, content="spamword"))
    assert bot.warnings.list_for(guild.id, member.id) == []


@pytest.mark.asyncio
async def test_aislamiento_automod_entre_guilds():
    bot = make_bot()
    await configure_automod(bot, 5000)
    security = Security(bot)

    guild_a = FakeGuild()
    guild_b = FakeGuild()
    guild_b.id = 6000

    await security.on_message(FakeMessage(guild_a, FakeMember(guild_a), content="spamword"))
    await security.on_message(FakeMessage(guild_b, FakeMember(guild_b), content="spamword"))

    assert len(bot.warnings.list_for(5000, 777)) == 1
    assert bot.warnings.list_for(6000, 777) == []


@pytest.mark.asyncio
async def test_anti_raid_detecta_pico_de_entradas():
    bot = make_bot()
    security = Security(bot)
    guild = FakeGuild()
    await bot.guild_config.update(
        guild.id,
        anti_raid_enabled=True,
        anti_raid_join_threshold=3,
        anti_raid_window=30,
        anti_raid_action="none",
    )

    for _ in range(3):
        await security.on_member_join(FakeMember(guild))

    assert len(security._join_history[guild.id]) == 3


@pytest.mark.asyncio
async def test_anti_raid_ignorado_si_desactivado():
    bot = make_bot()
    security = Security(bot)
    guild = FakeGuild()
    for _ in range(3):
        await security.on_member_join(FakeMember(guild))
    assert security._join_history.get(guild.id) is None