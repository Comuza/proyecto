"""Tests de advertencias persistentes y su aislamiento por servidor."""

import pytest

from bot.storage.warnings import WarningsStore


@pytest.mark.asyncio
async def test_warnings_aislados_por_servidor_y_usuario():
    store = WarningsStore()
    await store.add(1000, 3000, 4000, "spam")
    await store.add(1000, 3000, 4000, "flood")
    await store.add(2000, 3000, 4000, "otro servidor")

    assert len(store.list_for(1000, 3000)) == 2
    assert len(store.list_for(2000, 3000)) == 1
    assert store.list_for(1000, 9999) == []


@pytest.mark.asyncio
async def test_clear_solo_del_usuario_indicado():
    store = WarningsStore()
    await store.add(1000, 3000, 4000, "a")
    await store.add(1000, 3001, 4000, "b")

    removed = await store.clear(1000, 3000)
    assert removed == 1
    assert store.list_for(1000, 3000) == []
    assert len(store.list_for(1000, 3001)) == 1


@pytest.mark.asyncio
async def test_persistencia_warnings():
    store = WarningsStore()
    await store.add(1000, 3000, 4000, "razón")

    reloaded = WarningsStore()
    records = reloaded.list_for(1000, 3000)
    assert len(records) == 1
    assert records[0].reason == "razón"
    assert records[0].moderator_id == 4000
    assert records[0].created_at


@pytest.mark.asyncio
async def test_razon_vacia_usa_fallback():
    store = WarningsStore()
    await store.add(1000, 3000, 4000, "   ")
    assert store.list_for(1000, 3000)[0].reason == "Sin motivo indicado"