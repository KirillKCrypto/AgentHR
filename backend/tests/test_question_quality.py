"""Качество вопросов: типы, шаблоны и разнообразие теста."""

from collections import Counter
from uuid import uuid4

from sqlalchemy import delete, select

from app.db.session import async_session_factory
from app.llm.base import StructuredResult
from app.models import Question, Topic
from app.services.questions import (
    add_questions,
    ensure_question_bank,
    pick_test_questions,
    question_slots,
    question_text_is_allowed,
)


def test_question_slots_cover_all_types_and_difficulties() -> None:
    """Тест из 10 вопросов содержит все типы и сложности равномерно."""
    slots = question_slots(10)

    assert Counter(question_type for _, question_type in slots) == {
        "theory": 2,
        "scenario": 2,
        "analytical": 2,
        "diagnostic": 2,
        "architectural": 2,
    }
    assert Counter(difficulty for difficulty, _ in slots) == {
        1: 2,
        2: 2,
        3: 2,
        4: 2,
        5: 2,
    }


def test_forbidden_templates_and_code_are_rejected() -> None:
    """Шаблонные и практические вопросы не попадают в банк."""
    assert question_text_is_allowed("Что такое транзакция в базе данных?") is False
    assert question_text_is_allowed("Для чего используется индекс?") is False
    assert question_text_is_allowed("Дайте определение транзакции") is False
    assert question_text_is_allowed("```sql SELECT * FROM users```") is False
    assert question_text_is_allowed(
        "Почему транзакция с уровнем READ COMMITTED может увидеть разные строки?"
    ) is True


async def test_add_questions_skips_duplicate_principles(seeded_db: None) -> None:
    """Один принцип не добавляется дважды в одну партию."""
    async with async_session_factory() as session:
        topic = _topic()
        session.add(topic)
        await session.commit()
        try:
            inserted = await add_questions(
                session,
                topic.id,
                3,
                [
                    {
                        "text": "Почему повторное чтение может вернуть разные данные?",
                        "question_type": "analytical",
                        "competency": "изоляция транзакций",
                        "principle_key": "transaction_isolation",
                        "expected_points": ["уровень изоляции", "консистентность", "блокировки"],
                    },
                    {
                        "text": "Когда уровень READ COMMITTED видит новые строки?",
                        "question_type": "scenario",
                        "competency": "изоляция транзакций",
                        "principle_key": "transaction_isolation",
                        "expected_points": ["момент чтения", "снимок данных", "повторное чтение"],
                    },
                ],
                question_type="analytical",
                source="manual",
            )
            await session.commit()

            assert inserted == 1
            count = len(
                (
                    await session.scalars(
                        select(Question).where(Question.topic_id == topic.id)
                    )
                ).all()
            )
            assert count == 1
        finally:
            await _cleanup(session, topic.id)


async def test_pick_test_questions_uses_type_slots(seeded_db: None) -> None:
    """Выборка теста сохраняет разнообразие типов и принципов."""
    async with async_session_factory() as session:
        topic = _topic()
        session.add(topic)
        await session.commit()
        try:
            for index, (difficulty, question_type) in enumerate(
                question_slots(10), start=1
            ):
                await add_questions(
                    session,
                    topic.id,
                    difficulty,
                    [
                        {
                            "text": f"Вопрос {index}: как выбрать решение для условия {index}?",
                            "question_type": question_type,
                            "competency": f"компетенция {index}",
                            "principle_key": f"principle_{index}",
                            "expected_points": ["причина", "решение", "ограничение"],
                        }
                    ],
                    question_type=question_type,
                    source="manual",
                )
            await session.commit()

            picked = await pick_test_questions(session, topic.id, count=10)

            assert len(picked) == 10
            assert Counter(item.question_type for item in picked) == {
                "theory": 2,
                "scenario": 2,
                "analytical": 2,
                "diagnostic": 2,
                "architectural": 2,
            }
            assert len({item.principle_key for item in picked}) == 10
        finally:
            await _cleanup(session, topic.id)


class BatchProvider:
    """Провайдер, который отвечает на весь batch одним вызовом."""

    def __init__(self) -> None:
        self.calls = 0

    async def generate_structured(
        self,
        messages,
        schema,
        *,
        schema_name: str = "result",
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> StructuredResult:
        self.calls += 1
        call = self.calls
        return StructuredResult(
            data={
                "questions": [
                    {
                        "slot": index,
                        "text": (
                            f"Какой принцип проверяет ситуация {call}-{index}?"
                        ),
                        "competency": f"компетенция {call}-{index}",
                        "principle_key": f"batch_principle_{call}_{index}",
                        "expected_points": ["причина", "решение", "ограничение"],
                    }
                    for index in range(1, 11)
                ]
            }
        )


async def test_ensure_question_bank_uses_parallel_batches(seeded_db: None) -> None:
    """Ленивая генерация банка укладывается в два параллельных batch-вызова."""
    async with async_session_factory() as session:
        topic = _topic()
        session.add(topic)
        await session.commit()
        try:
            provider = BatchProvider()
            added = await ensure_question_bank(
                session, topic, count=10, provider=provider
            )
            await session.commit()

            assert added == 10
            assert provider.calls == 2
        finally:
            await _cleanup(session, topic.id)


def _topic() -> Topic:
    return Topic(
        key=f"quality-{uuid4().hex}",
        name="Проверка качества",
        description="тестовая тема",
        category="test",
    )


async def _cleanup(session, topic_id) -> None:
    await session.execute(delete(Question).where(Question.topic_id == topic_id))
    await session.execute(delete(Topic).where(Topic.id == topic_id))
    await session.commit()
