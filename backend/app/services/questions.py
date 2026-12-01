"""Банк вопросов: добавление, выборка и счётчики."""

import asyncio
import hashlib
import re
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.base import LLMProvider
from app.models import Question, Topic, TopicTestResult, UserSkillState
from app.questions.generator import QUESTION_TYPES, generate_question_batch
from app.services.normalization import normalize_name
from app.services.review import next_review

BASE_TYPE_DIFFICULTY = {
    "theory": 1,
    "scenario": 2,
    "analytical": 3,
    "diagnostic": 4,
    "architectural": 5,
}
QUESTION_BATCH_CHUNK_SIZE = 5

FORBIDDEN_QUESTION_PATTERNS = (
    re.compile(r"^\s*что такое\b", re.IGNORECASE),
    re.compile(r"^\s*для чего используется\b", re.IGNORECASE),
    re.compile(r"^\s*дайте определение\b", re.IGNORECASE),
    re.compile(r"^\s*определите понятие\b", re.IGNORECASE),
)
PRACTICAL_ARTIFACT_MARKERS = (
    "```",
    "traceback (most recent call last)",
    "stack trace",
    "exception in thread",
    "segmentation fault",
)


@dataclass(frozen=True)
class QuestionItem:
    """Вопрос банка для ответа API и тренировки."""

    id: uuid.UUID
    topic_id: uuid.UUID
    difficulty: int
    question_type: str
    competency: str
    principle_key: str | None
    text: str
    expected_points: tuple[str, ...]
    source: str


def question_slots(count: int) -> list[tuple[int, str]]:
    """Сбалансированный набор «сложность + тип» для теста."""
    total = max(1, count)
    slots: list[tuple[int, str]] = []
    for index in range(total):
        question_type = QUESTION_TYPES[index % len(QUESTION_TYPES)]
        stage = index // len(QUESTION_TYPES)
        difficulty = ((BASE_TYPE_DIFFICULTY[question_type] - 1 + stage) % 5) + 1
        slots.append((difficulty, question_type))
    return slots


def question_text_is_allowed(text: str) -> bool:
    """Отсеивает шаблонные вопросы и практические артефакты."""
    lowered = text.strip().lower()
    if len(lowered) < 10:
        return False
    if any(pattern.search(lowered) for pattern in FORBIDDEN_QUESTION_PATTERNS):
        return False
    return not any(marker in lowered for marker in PRACTICAL_ARTIFACT_MARKERS)


def default_principle_key(text: str) -> str:
    """Резервный ключ принципа, если модель его не вернула."""
    return hashlib.sha256(normalize_name(text).encode("utf-8")).hexdigest()[:32]


def fingerprint(topic_id: uuid.UUID, difficulty: int, text: str) -> str:
    """Стабильный хеш вопроса: тема, сложность и текст без регистра."""
    normalized = normalize_name(text)
    return hashlib.sha256(f"{topic_id}:{difficulty}:{normalized}".encode()).hexdigest()


# Потолок подтверждённого уровня по самой сложной решённой задаче.
# Нельзя подтвердить 100 только вопросами уровня 1–2.
_LEVEL_CAP_BY_DIFFICULTY = {0: 0, 1: 60, 2: 70, 3: 85, 4: 95, 5: 100}


def quiz_level(score: float, max_correct_difficulty: int) -> int:
    """Уровень теста с поправкой на сложность решённых вопросов."""
    if max_correct_difficulty <= 0:
        return 0
    raw = round(score * 100)
    return min(raw, _LEVEL_CAP_BY_DIFFICULTY.get(max_correct_difficulty, 100))


def clean_points(values: Any) -> list[str]:
    """Оставляет непустые эталонные пункты."""
    if not isinstance(values, (list, tuple)):
        return []
    return [str(value).strip() for value in values if str(value).strip()][:8]


async def add_questions(
    session: AsyncSession,
    topic_id: uuid.UUID,
    difficulty: int | None,
    questions: list[dict[str, Any]],
    *,
    question_type: str | None = None,
    source: str = "llm",
) -> int:
    """Добавляет вопросы без дублей; возвращает число новых строк."""
    inserted = 0
    seen_principles: set[str] = set()
    for item in questions:
        text = " ".join(str(item.get("text") or "").split())
        if not question_text_is_allowed(text):
            continue
        item_difficulty = item.get("difficulty")
        resolved_difficulty = (
            item_difficulty
            if isinstance(item_difficulty, int) and 1 <= item_difficulty <= 5
            else difficulty
        )
        if resolved_difficulty is None:
            resolved_difficulty = 3
        item_type = item.get("question_type")
        resolved_type = (
            item_type
            if isinstance(item_type, str) and item_type in QUESTION_TYPES
            else question_type or "theory"
        )
        principle_key = str(
            item.get("principle_key")
            or default_principle_key(f"{text}:{resolved_difficulty}:{resolved_type}")
        )[:64]
        if principle_key in seen_principles:
            continue
        seen_principles.add(principle_key)
        statement = (
            pg_insert(Question)
            .values(
                topic_id=topic_id,
                difficulty=resolved_difficulty,
                question_type=resolved_type,
                competency=str(item.get("competency") or "")[:200],
                principle_key=principle_key,
                text=text,
                expected_points=clean_points(item.get("expected_points")),
                source=source,
                fingerprint=fingerprint(topic_id, resolved_difficulty, text),
            )
            .on_conflict_do_nothing(index_elements=[Question.fingerprint])
        )
        result = await session.execute(statement)
        inserted += result.rowcount or 0
    return inserted


async def count_by_difficulty(
    session: AsyncSession,
    topic_id: uuid.UUID,
    difficulty: int,
    *,
    question_type: str | None = None,
) -> int:
    """Сколько вопросов уже есть по теме, сложности и типу."""
    statement = select(func.count()).select_from(Question).where(
        Question.topic_id == topic_id,
        Question.difficulty == difficulty,
    )
    if question_type is not None:
        statement = statement.where(Question.question_type == question_type)
    return (await session.scalar(statement)) or 0


async def count_by_topic(
    session: AsyncSession,
    topic_ids: list[uuid.UUID],
) -> dict[uuid.UUID, int]:
    """Счётчики вопросов по списку тем одним запросом."""
    if not topic_ids:
        return {}
    rows = (
        await session.execute(
            select(Question.topic_id, func.count())
            .where(Question.topic_id.in_(topic_ids))
            .group_by(Question.topic_id)
        )
    ).all()
    return {topic_id: count for topic_id, count in rows}


async def pick_questions(
    session: AsyncSession,
    topic_id: uuid.UUID,
    *,
    difficulty: int | None = None,
    question_type: str | None = None,
    limit: int = 5,
    exclude_ids: set[uuid.UUID] | None = None,
    exclude_principles: set[str] | None = None,
) -> tuple[QuestionItem, ...]:
    """Случайная выборка вопросов по теме, сложности и типу."""
    statement = select(Question).where(Question.topic_id == topic_id)
    if difficulty is not None:
        statement = statement.where(Question.difficulty == difficulty)
    if question_type is not None:
        statement = statement.where(Question.question_type == question_type)
    if exclude_ids:
        statement = statement.where(Question.id.not_in(exclude_ids))
    if exclude_principles:
        statement = statement.where(
            Question.principle_key.is_(None)
            | Question.principle_key.not_in(exclude_principles)
        )
    rows = (
        await session.scalars(statement.order_by(func.random()).limit(max(1, limit)))
    ).all()
    return tuple(
        QuestionItem(
            id=row.id,
            topic_id=row.topic_id,
            difficulty=row.difficulty,
            question_type=row.question_type,
            competency=row.competency,
            principle_key=row.principle_key,
            text=row.text,
            expected_points=tuple(row.expected_points or ()),
            source=row.source,
        )
        for row in rows
    )


async def ensure_question_bank(
    session: AsyncSession,
    topic: Topic,
    *,
    count: int = 10,
    provider: LLMProvider | None = None,
) -> int:
    """Добирает банк темы по слотам «сложность + тип» одним LLM-вызовом.

    Сбой генерации не роняет тест: маршрут использует то, что уже есть.
    """
    if provider is None:
        return 0

    wanted = Counter(question_slots(count))
    pending: list[tuple[int, str]] = []
    for (difficulty, question_type), required in wanted.items():
        existing = await count_by_difficulty(
            session,
            topic.id,
            difficulty,
            question_type=question_type,
        )
        pending.extend([(difficulty, question_type)] * max(0, required - existing))
    if not pending:
        return 0

    added = 0
    for _ in range(2):
        chunks = [
            pending[index : index + QUESTION_BATCH_CHUNK_SIZE]
            for index in range(0, len(pending), QUESTION_BATCH_CHUNK_SIZE)
        ]
        batch_results = await asyncio.gather(
            *(
                generate_question_batch(provider, topic, chunk)
                for chunk in chunks
            )
        )
        generated = [item for result in batch_results for item in result]
        if not generated:
            break
        added += await add_questions(session, topic.id, None, generated)
        await session.flush()

        existing_counts = Counter(
            {
                (difficulty, question_type): await count_by_difficulty(
                    session,
                    topic.id,
                    difficulty,
                    question_type=question_type,
                )
                for difficulty, question_type in wanted
            }
        )
        pending = list((wanted - existing_counts).elements())
        if not pending:
            break
    return added


async def pick_test_questions(
    session: AsyncSession,
    topic_id: uuid.UUID,
    *,
    count: int = 10,
    strict_types: bool = True,
) -> tuple[QuestionItem, ...]:
    """Собирает тест по слотам «сложность + тип» без повторов принципа.

    Для 10 вопросов каждый тип встречается дважды, а сложности 1–5
    распределены по два. При strict_types=False недостающие типы можно
    заменить любыми вопросами — это режим предпросмотра банка.
    """
    count = max(1, count)
    selected: list[QuestionItem] = []
    selected_ids: set[uuid.UUID] = set()
    selected_principles: set[str] = set()

    for difficulty, question_type in question_slots(count):
        if len(selected) >= count:
            break
        picked = await pick_questions(
            session,
            topic_id,
            difficulty=difficulty,
            question_type=question_type,
            limit=1,
            exclude_ids=selected_ids,
            exclude_principles=selected_principles,
        )
        if not picked:
            picked = await pick_questions(
                session,
                topic_id,
                question_type=question_type,
                limit=1,
                exclude_ids=selected_ids,
                exclude_principles=selected_principles,
            )
        if not picked and not strict_types:
            picked = await pick_questions(
                session,
                topic_id,
                limit=1,
                exclude_ids=selected_ids,
                exclude_principles=selected_principles,
            )
        if picked:
            item = picked[0]
            selected.append(item)
            selected_ids.add(item.id)
            if item.principle_key:
                selected_principles.add(item.principle_key)

    selected.sort(key=lambda item: (item.difficulty, item.question_type, item.id))
    return tuple(selected[:count])


MAX_TEST_ATTEMPTS = 2


class TestAlreadyCompleted(ValueError):
    """Лимит попыток по теме исчерпан."""


async def count_test_attempts(
    session: AsyncSession,
    user_id: uuid.UUID,
    topic_id: uuid.UUID,
) -> int:
    """Сколько попыток теста уже было по теме."""
    return (
        await session.scalar(
            select(func.count())
            .select_from(TopicTestResult)
            .where(
                TopicTestResult.user_id == user_id,
                TopicTestResult.topic_id == topic_id,
            )
        )
    ) or 0


async def get_test_results(
    session: AsyncSession,
    user_id: uuid.UUID,
    topic_id: uuid.UUID,
) -> list[TopicTestResult]:
    """Все попытки по теме, от первой к последней."""
    return list(
        (
            await session.scalars(
                select(TopicTestResult)
                .where(
                    TopicTestResult.user_id == user_id,
                    TopicTestResult.topic_id == topic_id,
                )
                .order_by(TopicTestResult.attempt_no, TopicTestResult.completed_at)
            )
        ).all()
    )


async def get_test_result(
    session: AsyncSession,
    user_id: uuid.UUID,
    topic_id: uuid.UUID,
) -> TopicTestResult | None:
    """Лучший результат теста по теме."""
    return await session.scalar(
        select(TopicTestResult)
        .where(
            TopicTestResult.user_id == user_id,
            TopicTestResult.topic_id == topic_id,
        )
        .order_by(
            TopicTestResult.score.desc(),
            TopicTestResult.level.desc(),
            TopicTestResult.completed_at.desc(),
        )
        .limit(1)
    )


async def save_test_result(
    session: AsyncSession,
    user_id: uuid.UUID,
    topic: Topic,
    *,
    score: float,
    level: int,
    correct_count: int,
    total: int,
    details: list[dict[str, Any]],
) -> TopicTestResult:
    """Сохраняет попытку и обновляет профиль лучшим результатом."""
    attempts = await count_test_attempts(session, user_id, topic.id)
    if attempts >= MAX_TEST_ATTEMPTS:
        raise TestAlreadyCompleted("Лимит попыток по этой теме исчерпан")

    result = TopicTestResult(
        user_id=user_id,
        topic_id=topic.id,
        attempt_no=attempts + 1,
        score=score,
        level=level,
        correct_count=correct_count,
        total=total,
        details=details,
    )
    session.add(result)

    state = await session.scalar(
        select(UserSkillState).where(
            UserSkillState.user_id == user_id,
            UserSkillState.topic_id == topic.id,
        )
    )
    if state is None:
        state = UserSkillState(user_id=user_id, topic_id=topic.id)
        session.add(state)
        state.proficiency = level
        state.confidence = round(min(0.95, 0.5 + 0.45 * score), 3)
        state.source = "test"
        state.evidence_type = "test"
        state.verified_level = level
    else:
        # Новая попытка не должна ухудшать подтверждённый уровень.
        best_level = max(state.verified_level or 0, level)
        if best_level > (state.verified_level or 0):
            state.verified_level = best_level
        if level > state.proficiency:
            state.proficiency = level
            state.confidence = round(min(0.95, 0.5 + 0.45 * score), 3)
            state.source = "test"
            state.evidence_type = "test"

    state.review_due_at, state.review_interval_days = next_review(
        state.verified_level or level, state.review_interval_days
    )
    state.last_assessed = datetime.now(UTC)
    state.evidence = [
        *(state.evidence or []),
        {
            "type": "test",
            "text": f"Тест по теме: {correct_count} из {total} верно",
            "score": level,
            "attempt": attempts + 1,
        },
    ][-10:]

    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise TestAlreadyCompleted("Не удалось сохранить попытку теста") from exc
    return result

