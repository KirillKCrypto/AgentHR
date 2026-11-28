"""Пользовательские настройки LLM: шифрование и изоляция ключей."""

from uuid import UUID

import pytest
from fastapi import HTTPException

from app.api.deps import get_llm_provider
from app.core.config import get_settings
from app.db.session import async_session_factory
from app.models import User, UserLLMSettings
from app.services.llm_settings import decrypt_api_key
from tests.conftest import ApiUser

API_KEY = "sk-test-deepseek-1234567890"


async def test_llm_settings_start_empty(api_user: ApiUser) -> None:
    """У нового пользователя ключ не настроен."""
    response = await api_user.client.get("/settings/llm", headers=api_user.headers)

    assert response.status_code == 200
    assert response.json()["configured"] is False


async def test_llm_settings_save_masks_and_encrypts_key(api_user: ApiUser) -> None:
    """Ключ не возвращается в API и хранится в БД зашифрованным."""
    response = await api_user.client.put(
        "/settings/llm",
        json={"provider": "deepseek", "api_key": API_KEY, "model": "deepseek-chat"},
        headers=api_user.headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["configured"] is True
    assert body["provider"] == "deepseek"
    assert body["model"] == "deepseek-chat"
    assert body["key_hint"] == "7890"
    assert API_KEY not in response.text

    async with async_session_factory() as session:
        row = await session.get(UserLLMSettings, UUID(api_user.user_id))
        assert row is not None
        assert row.encrypted_api_key != API_KEY
        assert decrypt_api_key(row.encrypted_api_key, get_settings()) == API_KEY


async def test_llm_settings_requires_key_on_first_save(api_user: ApiUser) -> None:
    """Без ключа первичная настройка не сохраняется."""
    response = await api_user.client.put(
        "/settings/llm",
        json={"provider": "openai", "model": "gpt-4o-mini"},
        headers=api_user.headers,
    )

    assert response.status_code == 422


async def test_llm_settings_update_without_key_keeps_old_key(api_user: ApiUser) -> None:
    """Повторное сохранение без ключа не стирает старый ключ."""
    first = await api_user.client.put(
        "/settings/llm",
        json={"provider": "deepseek", "api_key": API_KEY},
        headers=api_user.headers,
    )
    assert first.status_code == 200
    async with async_session_factory() as session:
        before = await session.get(UserLLMSettings, UUID(api_user.user_id))
        assert before is not None
        encrypted_before = before.encrypted_api_key

    second = await api_user.client.put(
        "/settings/llm",
        json={"provider": "deepseek", "model": "deepseek-reasoner"},
        headers=api_user.headers,
    )
    assert second.status_code == 200
    assert second.json()["model"] == "deepseek-reasoner"
    assert second.json()["key_hint"] == "7890"

    async with async_session_factory() as session:
        after = await session.get(UserLLMSettings, UUID(api_user.user_id))
        assert after is not None
        assert after.encrypted_api_key == encrypted_before


async def test_llm_settings_are_user_scoped(api_user: ApiUser, second_user: ApiUser) -> None:
    """Чужой пользователь не видит ключ и не может его проверить."""
    saved = await api_user.client.put(
        "/settings/llm",
        json={"provider": "deepseek", "api_key": API_KEY},
        headers=api_user.headers,
    )
    assert saved.status_code == 200

    response = await second_user.client.get(
        "/settings/llm", headers=second_user.headers
    )
    assert response.status_code == 200
    assert response.json()["configured"] is False


async def test_llm_provider_requires_user_settings(api_user: ApiUser) -> None:
    """Без пользовательских настроек провайдер не создаётся."""
    async with async_session_factory() as session:
        user = await session.get(User, UUID(api_user.user_id))
        assert user is not None
        generator = get_llm_provider(user, session)
        with pytest.raises(HTTPException) as exc:
            await generator.__anext__()
        assert exc.value.status_code == 409


async def test_llm_test_endpoint(api_user: ApiUser) -> None:
    """Проверка ключа обновляет статус валидации."""
    api_user.provider.responses["llm_settings_test"] = {"status": "ok"}
    saved = await api_user.client.put(
        "/settings/llm",
        json={"provider": "deepseek", "api_key": API_KEY},
        headers=api_user.headers,
    )
    assert saved.status_code == 200

    response = await api_user.client.post(
        "/settings/llm/test", headers=api_user.headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    assert response.json()["latency_ms"] is not None


async def test_llm_settings_requires_new_key_when_provider_changes(api_user: ApiUser) -> None:
    """Смена провайдера без нового ключа запрещена."""
    saved = await api_user.client.put(
        "/settings/llm",
        json={"provider": "deepseek", "api_key": API_KEY},
        headers=api_user.headers,
    )
    assert saved.status_code == 200

    changed = await api_user.client.put(
        "/settings/llm",
        json={"provider": "openai", "model": "gpt-4o-mini"},
        headers=api_user.headers,
    )

    assert changed.status_code == 422


async def test_llm_settings_delete(api_user: ApiUser) -> None:
    """Удаление ключа отключает LLM."""
    saved = await api_user.client.put(
        "/settings/llm",
        json={"provider": "deepseek", "api_key": API_KEY},
        headers=api_user.headers,
    )
    assert saved.status_code == 200

    deleted = await api_user.client.delete(
        "/settings/llm", headers=api_user.headers
    )
    assert deleted.status_code == 204

    response = await api_user.client.get("/settings/llm", headers=api_user.headers)
    assert response.json()["configured"] is False
