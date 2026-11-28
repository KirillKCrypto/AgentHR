"""Пользовательские настройки LLM: пресеты, шифрование и провайдер."""

import base64
import hashlib
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.llm.base import LLMConfigurationError, LLMProvider
from app.llm.openai import OpenAIProvider
from app.models import UserLLMSettings


class LlmSettingsError(ValueError):
    """Некорректные или нерасшифровываемые настройки LLM."""


@dataclass(frozen=True)
class ProviderPreset:
    """Параметры OpenAI-совместимого провайдера."""

    base_url: str
    default_model: str
    structured_mode: str


PROVIDER_PRESETS: dict[str, ProviderPreset] = {
    "deepseek": ProviderPreset(
        base_url="https://api.deepseek.com",
        default_model="deepseek-chat",
        structured_mode="json_object",
    ),
    "openai": ProviderPreset(
        base_url="https://api.openai.com/v1",
        default_model="gpt-4o-mini",
        structured_mode="json_schema",
    ),
}


def resolve_provider(
    provider: str,
    model: str | None,
) -> tuple[ProviderPreset, str]:
    """Возвращает пресет и итоговую модель."""
    preset = PROVIDER_PRESETS.get(provider)
    if preset is None:
        raise LlmSettingsError("Поддерживаются только провайдеры deepseek и openai")
    resolved_model = (model or preset.default_model).strip()
    if not resolved_model:
        raise LlmSettingsError("Укажите модель LLM")
    if len(resolved_model) > 100:
        raise LlmSettingsError("Название модели слишком длинное")
    return preset, resolved_model


def _fernet(settings: Settings) -> Fernet:
    digest = hashlib.sha256(settings.settings_encryption_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_api_key(api_key: str, settings: Settings) -> str:
    """Шифрует ключ перед сохранением в БД."""
    return _fernet(settings).encrypt(api_key.encode("utf-8")).decode("ascii")


def decrypt_api_key(encrypted: str, settings: Settings) -> str:
    """Расшифровывает ключ; ошибка означает смену мастер-ключа или порчу данных."""
    try:
        return _fernet(settings).decrypt(encrypted.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise LlmSettingsError(
            "Не удалось расшифровать ключ. Сохраните ключ в настройках заново."
        ) from exc


def key_hint(api_key: str) -> str:
    """Последние 4 символа ключа для безопасного отображения."""
    return api_key[-4:] if len(api_key) >= 4 else ""


def create_user_llm_provider(
    row: UserLLMSettings,
    settings: Settings,
) -> LLMProvider:
    """Создаёт провайдер из сохранённых настроек пользователя."""
    api_key = decrypt_api_key(row.encrypted_api_key, settings)
    if not api_key:
        raise LLMConfigurationError("Ключ LLM пуст")
    return OpenAIProvider(
        api_key=api_key,
        model=row.model,
        base_url=row.base_url,
        timeout=settings.openai_timeout_seconds,
        max_retries=settings.openai_max_retries,
        structured_mode=row.structured_mode,
    )
