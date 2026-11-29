"""Тесты настроек подключения к БД для деплоя."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_database_url_strips_quotes_and_normalizes_neon() -> None:
    """Строка в кавычках из панели хостинга превращается в URL для asyncpg."""
    settings = Settings(
        _env_file=None,
        database_url='"postgresql://user:pass@host/db?sslmode=require&channel_binding=require"',
    )

    assert settings.database_url == "postgresql+asyncpg://user:pass@host/db?ssl=require"


def test_database_url_strips_copied_key_prefix() -> None:
    """Случайно скопированный префикс DATABASE_URL= не ломает разбор."""
    settings = Settings(
        _env_file=None,
        database_url="DATABASE_URL=postgresql://user:pass@host/db",
    )

    assert settings.database_url == "postgresql+asyncpg://user:pass@host/db"


def test_empty_unpooled_url_falls_back_to_primary() -> None:
    """Пустой DATABASE_URL_UNPOOLED не перекрывает основной URL."""
    settings = Settings(
        _env_file=None,
        database_url="postgresql://user:pass@host/db",
        database_url_unpooled="",
    )

    assert settings.database_url_unpooled is None


def test_empty_database_url_raises_clear_error() -> None:
    """Пустой DATABASE_URL даёт понятную ошибку вместо падения Alembic."""
    with pytest.raises(ValidationError, match="DATABASE_URL не задан"):
        Settings(_env_file=None, database_url="")


def test_invalid_database_url_raises_clear_error() -> None:
    """Некорректная строка не доходит до SQLAlchemy."""
    with pytest.raises(ValidationError, match="Некорректный URL базы данных"):
        Settings(_env_file=None, database_url="not-a-url")


def test_placeholder_database_url_raises_clear_error() -> None:
    """Placeholder из документации не принимается за строку подключения."""
    with pytest.raises(ValidationError, match="placeholder"):
        Settings(_env_file=None, database_url="<pooled Neon URL>")


def test_stt_values_strip_quotes_and_spaces() -> None:
    """STT URL и секрет очищаются от кавычек и пробелов."""
    settings = Settings(
        _env_file=None,
        stt_base_url=' "https://cap--agenthr-stt-web.modal.run" ',
        stt_shared_secret=" secret-value\n",
    )

    assert settings.stt_base_url == "https://cap--agenthr-stt-web.modal.run"
    assert settings.stt_shared_secret == "secret-value"
