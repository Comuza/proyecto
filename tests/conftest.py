"""Configuración de pytest para el bot."""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Aísla la persistencia en un directorio temporal por test."""
    data_dir = tmp_path / "botdata"
    data_dir.mkdir()
    monkeypatch.setenv("BOT_DATA_DIR", str(data_dir))
    yield
    monkeypatch.delenv("BOT_DATA_DIR", raising=False)