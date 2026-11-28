"""Удаление тестовых вопросов, попавших в рабочую БД.

Запуск:
    uv run python -m app.maintenance.clean_test_questions --dry-run
    uv run python -m app.maintenance.clean_test_questions
"""

import argparse
import asyncio

from sqlalchemy import Text, cast, delete, or_, select

from app.db.session import async_session_factory
from app.models import Question, Topic


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Удалить тестовые вопросы из банка")
    parser.add_argument("--dry-run", action="store_true", help="Только показать план")
    return parser


async def clean(dry_run: bool) -> tuple[int, int]:
    """Возвращает число найденных и удалённых вопросов."""
    async with async_session_factory() as session:
        python_topic_id = await session.scalar(
            select(Topic.id).where(Topic.key == "python")
        )
        conditions = [
            Question.source == "test",
            Question.text.ilike("Тестовый %вопрос%"),
            cast(Question.options, Text).ilike('%"Вариант A"%'),
            Question.text.ilike("%CustomFramework%"),
        ]
        if python_topic_id is not None:
            conditions.append(
                (Question.topic_id == python_topic_id)
                & Question.text.ilike("%Что такое декоратор%")
            )

        query = select(Question).where(or_(*conditions))
        questions = (await session.scalars(query)).all()
        count = len(questions)
        if not dry_run and count:
            await session.execute(
                delete(Question).where(or_(*conditions))
            )
            await session.commit()
        return count, count if not dry_run else 0


async def main() -> None:
    args = _parser().parse_args()
    found, removed = await clean(args.dry_run)
    mode = "будет удалено" if args.dry_run else "удалено"
    print(f"Найдено тестовых вопросов: {found}. {mode}: {removed}.")


if __name__ == "__main__":
    asyncio.run(main())
