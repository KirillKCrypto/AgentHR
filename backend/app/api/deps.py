"""Общие зависимости FastAPI."""

from collections.abc import AsyncGenerator
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decode_token
from app.db.session import get_db
from app.embeddings import create_embedding_provider
from app.embeddings.base import EmbeddingProvider
from app.llm.base import LLMConfigurationError, LLMProvider
from app.models import User, UserLLMSettings
from app.services.llm_settings import LlmSettingsError, create_user_llm_provider

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Возвращает пользователя по access-токену из заголовка Authorization."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    try:
        user_id = decode_token(credentials.credentials, expected_type="access")
    except jwt.InvalidTokenError as exc:
        raise unauthorized from exc

    user = await db.get(User, user_id)
    if user is None:
        raise unauthorized
    return user


async def get_optional_llm_provider(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AsyncGenerator[LLMProvider | None]:
    """Провайдер пользователя для необязательных улучшений.

    Если ключ не настроен или не расшифровывается, возвращает None вместо 409.
    """
    row = await db.get(UserLLMSettings, current_user.id)
    if row is None:
        yield None
        return
    try:
        provider = create_user_llm_provider(row, get_settings())
    except (LlmSettingsError, LLMConfigurationError):
        yield None
        return
    try:
        yield provider
    finally:
        await provider.close()


async def get_llm_provider(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AsyncGenerator[LLMProvider]:
    """Провайдер из сохранённых настроек текущего пользователя."""
    row = await db.get(UserLLMSettings, current_user.id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="LLM не настроен. Добавьте API-ключ в настройках.",
        )
    try:
        provider = create_user_llm_provider(row, get_settings())
    except (LlmSettingsError, LLMConfigurationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    try:
        yield provider
    finally:
        await provider.close()


@lru_cache
def get_embedder() -> EmbeddingProvider:
    """Единый провайдер эмбеддингов (модель загружается лениво, один раз)."""
    return create_embedding_provider(get_settings())


CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_db)]
LlmProvider = Annotated[LLMProvider, Depends(get_llm_provider)]
OptionalLlmProvider = Annotated[LLMProvider | None, Depends(get_optional_llm_provider)]
Embedder = Annotated[EmbeddingProvider, Depends(get_embedder)]
