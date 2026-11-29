"""Настройки приложения (pydantic-settings).

Значения читаются из переменных окружения и файла `backend/.env`
(шаблон — `backend/.env.example`).
"""

from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def _clean_database_url(value: str) -> str:
    """Убирает кавычки, пробелы и случайно скопированный префикс KEY=."""
    cleaned = value.strip().strip('"').strip("'").strip()
    for prefix in ("DATABASE_URL_UNPOOLED=", "DATABASE_URL="):
        if cleaned.startswith(prefix):
            return cleaned[len(prefix) :].strip()
    return cleaned


def _normalize_database_url(value: str) -> str:
    """Приводит Neon/Postgres URL к asyncpg и убирает несовместимые query-параметры."""
    if value.startswith("<") and value.endswith(">"):
        raise ValueError(
            "Вместо строки подключения вставлен placeholder. "
            "Скопируйте реальный URL из Neon Console или .env.local."
        )
    if value.startswith(("postgresql://", "postgres://")):
        parts = urlsplit(value)
        original_query = parse_qsl(parts.query)
        query = [
            (key, item)
            for key, item in original_query
            if key not in {"channel_binding", "sslmode"}
        ]
        if any(key in {"channel_binding", "sslmode"} for key, _ in original_query):
            query.append(("ssl", "require"))
        value = urlunsplit(
            ("postgresql+asyncpg", parts.netloc, parts.path, urlencode(query), parts.fragment)
        )
    try:
        make_url(value)
    except ArgumentError as exc:
        raise ValueError(
            "Некорректный URL базы данных. Проверьте DATABASE_URL: "
            "нужна строка вида postgresql://user:password@host/db"
        ) from exc
    return value


class Settings(BaseSettings):
    """Настройки backend-приложения."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AgentHR API"
    environment: str = "local"
    # Локальный дефолт совпадает с infra/.env.example; переопределяется через backend/.env
    database_url: str = "postgresql+asyncpg://agenthr:agenthr@localhost:5433/agenthr"
    # Прямое подключение для Alembic/pg_dump: Neon DATABASE_URL_UNPOOLED.
    database_url_unpooled: str | None = None

    @field_validator("database_url", "database_url_unpooled", mode="before")
    @classmethod
    def clean_database_url(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Поддерживает строку, скопированную из Neon целиком или в кавычках."""
        if value is None:
            return None
        cleaned = _clean_database_url(str(value))
        if not cleaned:
            if info.field_name == "database_url_unpooled":
                return None
            raise ValueError(
                "DATABASE_URL не задан. Укажите строку подключения Neon "
                "в переменной окружения."
            )
        return cleaned

    @field_validator("stt_base_url", "stt_shared_secret", mode="before")
    @classmethod
    def clean_stt_value(cls, value: str | None) -> str | None:
        """Убирает кавычки и пробелы, случайно скопированные в панели хостинга."""
        if value is None:
            return None
        cleaned = str(value).strip().strip('"').strip("'").strip()
        return cleaned or None

    @field_validator("database_url", "database_url_unpooled", mode="after")
    @classmethod
    def normalize_database_url(cls, value: str | None) -> str | None:
        """Поддерживает connection string, скопированный из Neon."""
        return _normalize_database_url(value) if value else value
    # JWT: локальный dev-дефолт; в продакшене обязательно переопределить через .env
    jwt_secret_key: str = "dev-insecure-secret-change-me-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 30
    # Мастер-ключ для шифрования пользовательских API-ключей LLM.
    # В production задать отдельный длинный секрет в .env.
    settings_encryption_key: str = "dev-insecure-settings-key-change-me-in-production"
    # LLM: по умолчанию mock (без сети); openai требует ключ и модель
    llm_provider: str = "mock"
    openai_api_key: str | None = None
    openai_model: str | None = None
    openai_base_url: str | None = None  # для OpenAI-совместимых API (DeepSeek и другие)
    # Режим структурированного вывода:
    #   json_schema — штатный response_format=json_schema с откатом в промпт;
    #   json_object — response_format=json_object + схема в промпте (DeepSeek);
    #   prompt      — только схема в промпте, без response_format.
    llm_structured_mode: Literal["json_schema", "json_object", "prompt"] = "json_schema"
    # Таймаут одного запроса к LLM: внешние API отвечают неравномерно
    openai_timeout_seconds: float = 60.0
    # Повторы на уровне SDK: наш провайдер сам делает резервный запрос,
    # поэтому лишние ретраи только увеличивают худшее время ответа
    openai_max_retries: int = 0
    # CORS: браузерные источники, которым разрешены запросы.
    # В production задаётся JSON-массивом через переменную CORS_ORIGINS.
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    # Agent Harness: лимиты цикла
    agent_max_steps: int = 10
    agent_token_budget: int = 50000
    agent_timeout_seconds: float = 120
    agent_tool_timeout_seconds: float = 30
    # Эмбеддинги для нормализации навыков: none (по умолчанию, только alias + нечёткое
    # совпадение), local (локальная ONNX-модель), mock (тесты)
    embedding_provider: str = "none"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    # Порог косинусной близости, при котором навык сопоставляется с темой
    embedding_threshold: float = 0.35
    # Каталог кэша моделей (не коммитится)
    embedding_cache_dir: str = ".cache/fastembed"
    # Максимум новых provisional-тем на один документ. Если лимит исчерпан,
    # остальные незнакомые навыки попадают в одну тему «Новые навыки (на ревью)».
    # 0 — не создавать отдельные темы, сразу использовать review-тему.
    auto_topic_limit: int = 10
    # Автоматическое ревью provisional-тем после сохранения вакансии/резюме:
    # сначала дешёвые правила, затем LLM только для спорных тем. Ошибка ревью
    # не должна ломать загрузку документа, поэтому вызов выполняется best-effort.
    ontology_auto_review_enabled: bool = True
    # Минимальная уверенность LLM-решения, при которой оно применяется.
    # Ниже порога тема не остаётся на ручную проверку: решение «не навык»
    # уходит в общую тему «Прочее», неуверенные approve/merge — туда же.
    # Ручной разбор остаётся только на случай недоступной LLM.
    ontology_auto_review_min_confidence: float = 0.5
    # Косинусная близость, при которой тема автоматически сливается с canonical.
    # Значение намеренно высокое: merge необратимо меняет связи.
    ontology_auto_merge_similarity: float = 0.9
    # Сколько упоминаний в разных документах достаточно для авто-подтверждения
    # темы без LLM. 1 — подтверждать уже после первого документа.
    ontology_auto_approve_min_documents: int = 2
    # Предохранитель против всплеска LLM-вызовов: сколько тем проверять за прогон.
    ontology_auto_review_max_topics: int = 100
    # Интервью: время на один вопрос и запас на сеть/распознавание речи.
    answer_seconds: int = 300
    answer_grace_seconds: int = 60
    # STT-сервис (GigaAM). Пусто — голосовой ввод отключён.
    stt_base_url: str | None = None
    stt_timeout_seconds: float = 90.0
    # Общий секрет для STT: если задан, backend отправляет его в X-STT-Token.
    stt_shared_secret: str | None = None


@lru_cache
def get_settings() -> Settings:
    """Возвращает единственный экземпляр настроек (кэшируется)."""
    return Settings()
