"""Пользовательские настройки LLM."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UserLLMSettings(Base):
    """Ключ и модель LLM, привязанные к одному пользователю."""

    __tablename__ = "user_llm_settings"
    __table_args__ = (
        CheckConstraint(
            "provider IN ('deepseek', 'openai')",
            name="ck_user_llm_settings_provider",
        ),
        CheckConstraint(
            "structured_mode IN ('json_schema', 'json_object', 'prompt')",
            name="ck_user_llm_settings_structured_mode",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    base_url: Mapped[str] = mapped_column(String(500))
    structured_mode: Mapped[str] = mapped_column(String(20))
    encrypted_api_key: Mapped[str] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(String(8), default="")
    last_validated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:
        return f"<UserLLMSettings user_id={self.user_id} provider={self.provider!r}>"
