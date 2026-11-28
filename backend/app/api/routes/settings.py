"""Эндпоинты пользовательских настроек LLM."""

import logging
import time
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from app.api.deps import CurrentUser, DbSession, LlmProvider
from app.core.config import get_settings
from app.llm.base import ChatMessage
from app.models import UserLLMSettings
from app.schemas.llm_settings import LlmSettingsRead, LlmSettingsUpdate, LlmTestRead
from app.services.llm_settings import (
    LlmSettingsError,
    encrypt_api_key,
    key_hint,
    resolve_provider,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/settings", tags=["settings"])

TEST_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["status"],
    "properties": {"status": {"type": "string"}},
}


def _read(row: UserLLMSettings | None) -> LlmSettingsRead:
    if row is None:
        return LlmSettingsRead(configured=False)
    return LlmSettingsRead(
        configured=True,
        provider=row.provider,
        model=row.model,
        base_url=row.base_url,
        structured_mode=row.structured_mode,
        key_hint=row.key_hint,
        last_validated_at=row.last_validated_at,
        last_error=row.last_error,
    )


@router.get("/llm")
async def read_llm_settings(
    db: DbSession,
    current_user: CurrentUser,
) -> LlmSettingsRead:
    """Возвращает настройки без API-ключа."""
    row = await db.get(UserLLMSettings, current_user.id)
    return _read(row)


@router.put("/llm")
async def save_llm_settings(
    payload: LlmSettingsUpdate,
    db: DbSession,
    current_user: CurrentUser,
) -> LlmSettingsRead:
    """Сохраняет провайдер, модель и зашифрованный ключ."""
    row = await db.get(UserLLMSettings, current_user.id)
    if row is None and not payload.api_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Для первой настройки нужен API-ключ",
        )
    if row is not None and row.provider != payload.provider and not payload.api_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="При смене провайдера нужен новый API-ключ",
        )
    try:
        preset, model = resolve_provider(payload.provider, payload.model)
    except LlmSettingsError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    if row is None:
        row = UserLLMSettings(user_id=current_user.id)
        db.add(row)
    row.provider = payload.provider
    row.model = model
    row.base_url = preset.base_url
    row.structured_mode = preset.structured_mode
    if payload.api_key:
        clean_key = payload.api_key.strip()
        row.encrypted_api_key = encrypt_api_key(clean_key, get_settings())
        row.key_hint = key_hint(clean_key)
        row.last_validated_at = None
        row.last_error = None
    await db.commit()
    await db.refresh(row)
    return _read(row)


@router.post("/llm/test")
async def test_llm_settings(
    db: DbSession,
    current_user: CurrentUser,
    provider: LlmProvider,
) -> LlmTestRead:
    """Проверяет сохранённый ключ минимальным запросом."""
    row = await db.get(UserLLMSettings, current_user.id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="LLM не настроен. Добавьте API-ключ в настройках.",
        )
    started = time.perf_counter()
    try:
        await provider.generate_structured(
            messages=[
                ChatMessage(
                    role="user",
                    content='Верни JSON {"status":"ok"}.',
                )
            ],
            schema=TEST_SCHEMA,
            schema_name="llm_settings_test",
            temperature=0,
        )
    except Exception as exc:  # noqa: BLE001 — ошибки SDK нужно превратить в статус
        logger.warning("Проверка LLM-ключа не удалась: %s", type(exc).__name__)
        row.last_error = "Не удалось проверить ключ. Проверьте ключ и модель."
        await db.commit()
        return LlmTestRead(
            ok=False,
            error="Не удалось проверить ключ. Проверьте ключ и модель.",
        )
    row.last_validated_at = datetime.now(UTC)
    row.last_error = None
    await db.commit()
    return LlmTestRead(
        ok=True,
        latency_ms=round((time.perf_counter() - started) * 1000),
    )


@router.delete("/llm", status_code=status.HTTP_204_NO_CONTENT)
async def delete_llm_settings(
    db: DbSession,
    current_user: CurrentUser,
) -> None:
    """Удаляет ключ и настройки пользователя."""
    row = await db.get(UserLLMSettings, current_user.id)
    if row is not None:
        await db.delete(row)
        await db.commit()
