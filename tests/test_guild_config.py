"""Tests de aislamiento y persistencia de la configuración por servidor."""

import pytest

from bot.storage.guild_config import GuildConfigStore


@pytest.mark.asyncio
async def test_configuracion_aislada_por_servidor():
    store = GuildConfigStore()
    await store.set_channel(1000, "welcome_channel_id", 111)
    await store.set_channel(2000, "welcome_channel_id", 222)

    assert store.get(1000).welcome_channel_id == 111
    assert store.get(2000).welcome_channel_id == 222
    assert store.get(999).welcome_channel_id is None


@pytest.mark.asyncio
async def test_guild_sin_config_devuelve_modelo_vacio():
    store = GuildConfigStore()
    config = store.get(12345)
    assert config.welcome_channel_id is None
    assert config.welcome_enabled is True
    assert config.system_active("welcome") is False


@pytest.mark.asyncio
async def test_activar_canal_habilita_sistema():
    store = GuildConfigStore()
    await store.set_channel(1000, "leave_channel_id", 333)
    assert store.get(1000).system_active("leave") is True


@pytest.mark.asyncio
async def test_borrar_canal_desactiva_sistema():
    store = GuildConfigStore()
    await store.set_channel(1000, "logs_channel_id", 444)
    await store.clear_channel(1000, "logs_channel_id")
    config = store.get(1000)
    assert config.logs_channel_id is None
    assert config.logs_enabled is False
    assert config.system_active("logs") is False


@pytest.mark.asyncio
async def test_mute_role_aislado_por_servidor():
    store = GuildConfigStore()
    await store.update(1000, mute_role_id=555)
    assert store.get(1000).mute_role_id == 555
    assert store.get(2000).mute_role_id is None


@pytest.mark.asyncio
async def test_persistencia_entre_instancias():
    store = GuildConfigStore()
    await store.update(1000, mute_role_id=555, welcome_message="Bienvenido {user}")

    reloaded = GuildConfigStore()
    config = reloaded.get(1000)
    assert config.mute_role_id == 555
    assert config.welcome_message == "Bienvenido {user}"


@pytest.mark.asyncio
async def test_rechaza_campos_desconocidos():
    store = GuildConfigStore()
    with pytest.raises(ValueError):
        await store.update(1000, campo_inventado=True)


@pytest.mark.asyncio
async def test_rechaza_ids_invalidos():
    store = GuildConfigStore()
    with pytest.raises(ValueError):
        await store.update(1000, mute_role_id=-5)
    with pytest.raises(ValueError):
        await store.update(1000, automod_spam_threshold=0)


@pytest.mark.asyncio
async def test_migracion_formato_antiguo():
    """Un JSON con solo los 3 canales antiguos carga con los demás por defecto."""
    store = GuildConfigStore()
    store._data = {
        "1000": {
            "welcome_channel_id": 111,
            "leave_channel_id": None,
            "logs_channel_id": None,
        }
    }
    store._hydrate()
    config = store.get(1000)
    assert config.welcome_channel_id == 111
    assert config.welcome_enabled is True
    assert config.mute_role_id is None
    assert config.automod_enabled is False
    assert config.system_active("welcome") is True