"""Схемы пользовательских настроек LLM."""

from datetime import datetime

from pydantic import BaseModel, Field


class LlmSettingsRead(BaseModel):
    """Безопасное представление настроек: без API-ключа."""

    configured: bool = False
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    structured_mode: str | None = None
    key_hint: str | None = None
    last_validated_at: datetime | None = None
    last_error: str | None = None


class LlmSettingsUpdate(BaseModel):
    """Обновление настроек; api_key необязателен при повторном сохранении."""

    provider: str = Field(pattern="^(deepseek|openai)$")
    model: str | None = Field(default=None, max_length=100)
    api_key: str | None = Field(default=None, min_length=8, max_length=512)


class LlmTestRead(BaseModel):
    """Результат проверки ключа."""

    ok: bool
    latency_ms: int | None = None
    error: str | None = None
