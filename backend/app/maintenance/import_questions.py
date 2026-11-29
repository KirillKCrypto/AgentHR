"""Перенос банка вопросов из локальной БД в облачную.

Запуск из backend:
    uv run python -m app.maintenance.import_questions --dry-run
    uv run python -m app.maintenance.import_questions

По умолчанию source — локальный agenthr, target — DATABASE_URL_UNPOOLED
из backend/.env или ../.env.local.

Темы сопоставляются по `topics.key`, а не по UUID. Отсутствующие в target
темы создаются как provisional. Дубликаты отбрасываются по fingerprint,
существующие вопросы не перезаписываются.
"""

import argparse
import asyncio
from collections import Counter
from collections.abc import Mapping, Sequence

from sqlalchemy import Text, cast, not_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import _normalize_database_url, get_settings
from app.models import Question, Topic
from app.services.questions import fingerprint, normalize_name

LOCAL_URL = "postgresql+asyncpg://agenthr:agenthr@localhost:5433/agenthr"
BATCH_SIZE = 200


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Перенести банк вопросов в облачную БД")
    parser.add_argument("--source-url", default=LOCAL_URL)
    parser.add_argument(
        "--target-url",
        default=None,
        help="По умолчанию DATABASE_URL_UNPOOLED из настроек backend",
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser


def _safe_name(url: str) -> str:
    from sqlalchemy.engine import make_url

    parsed = make_url(url)
    return f"{parsed.host}/{parsed.database}"


def _source_filter():
    """Исключает тестовые артефакты из локального банка."""
    return (
        not_(Question.source == "test"),
        not_(Question.text.ilike("Тестовый %вопрос%")),
        not_(cast(Question.options, Text).ilike('%"Вариант A"%')),
        not_(Question.text.ilike("%CustomFramework%")),
    )


async def _load_topics(session: AsyncSession) -> dict[str, Topic]:
    topics = (await session.scalars(select(Topic))).all()
    return {topic.key: topic for topic in topics}


async def _load_questions(session: AsyncSession):
    return (
        await session.execute(
            select(Question, Topic.key)
            .join(Topic, Topic.id == Question.topic_id)
            .where(*_source_filter())
            .order_by(Question.created_at, Question.id)
        )
    ).all()


async def _existing_signatures(session: AsyncSession) -> set[tuple[str, int, str]]:
    """Подписи вопросов target: ключ темы, сложность, нормализованный текст.

    `fingerprint` включает UUID темы, поэтому между БД его сравнивать нельзя.
    """
    rows = (
        await session.execute(
            select(Topic.key, Question.difficulty, Question.text).join(
                Topic, Topic.id == Question.topic_id
            )
        )
    ).all()
    return {(key, difficulty, normalize_name(text)) for key, difficulty, text in rows}


def _signature(topic_key: str, difficulty: int, text: str) -> tuple[str, int, str]:
    return (topic_key, difficulty, normalize_name(text))


def _question_values(question: Question, target_topic_id) -> dict:
    return {
        "topic_id": target_topic_id,
        "difficulty": question.difficulty,
        "question_type": question.question_type,
        "competency": question.competency,
        "principle_key": question.principle_key,
        "text": question.text,
        "expected_points": question.expected_points,
        "options": question.options,
        "correct_option": question.correct_option,
        "explanation": question.explanation,
        "source": question.source,
        "fingerprint": fingerprint(target_topic_id, question.difficulty, question.text),
        "created_at": question.created_at,
    }


def _provisional_topic(source_topic: Topic) -> Topic:
    """Копия темы из source в статусе provisional для target."""
    return Topic(
        key=source_topic.key,
        name=source_topic.name,
        description=source_topic.description,
        category=source_topic.category,
        aliases=source_topic.aliases or [],
        ontology_version=source_topic.ontology_version,
        is_auto_generated=True,
        status="provisional",
        origin="import",
    )


def _plan_import(
    rows: Sequence[tuple[Question, str]],
    target_topics: Mapping[str, Topic],
    existing: set[tuple[str, int, str]],
) -> tuple[list[tuple[Question, str]], set[str], Counter]:
    """Отбирает уникальные вопросы и отсутствующие темы.

    Дубликаты определяются по нормализованному тексту, сложности и ключу темы,
    поэтому повторный импорт и совпадения с уже сгенерированными вопросами
    не создают копий.
    """
    stats: Counter = Counter()
    planned: list[tuple[Question, str]] = []
    missing_keys: set[str] = set()
    seen: set[tuple[str, int, str]] = set()
    for question, topic_key in rows:
        signature = _signature(topic_key, question.difficulty, question.text)
        if signature in existing or signature in seen:
            stats["duplicate"] += 1
            continue
        seen.add(signature)
        planned.append((question, topic_key))
        if topic_key not in target_topics:
            missing_keys.add(topic_key)
    stats["missing_topic"] = sum(
        1 for _, topic_key in planned if topic_key not in target_topics
    )
    stats["missing_topic_keys"] = len(missing_keys)
    return planned, missing_keys, stats


async def import_questions(
    source_url: str,
    target_url: str,
    *,
    dry_run: bool,
) -> Counter:
    source_engine = create_async_engine(
        _normalize_database_url(source_url), poolclass=NullPool
    )
    target_engine = create_async_engine(
        _normalize_database_url(target_url), poolclass=NullPool
    )
    source_factory = async_sessionmaker(source_engine, expire_on_commit=False)
    target_factory = async_sessionmaker(target_engine, expire_on_commit=False)
    stats: Counter = Counter()

    try:
        # Загружаем вопросы и темы до закрытия source-сессии.
        async with source_factory() as source:
            rows = await _load_questions(source)
            source_topics = await _load_topics(source)

        stats["read"] = len(rows)

        async with target_factory() as target:
            target_topics = await _load_topics(target)
            existing = await _existing_signatures(target)
            planned, missing_keys, plan_stats = _plan_import(
                rows, target_topics, existing
            )
            stats.update(plan_stats)

            if dry_run:
                new_topic_count = sum(
                    1 for _, topic_key in planned if topic_key not in target_topics
                )
                stats["would_insert"] = len(planned) - new_topic_count
                stats["would_insert_new_topic"] = new_topic_count
                return stats

            # Создаём отсутствующие темы как provisional, чтобы не терять вопросы.
            for topic_key in sorted(missing_keys):
                source_topic = source_topics.get(topic_key)
                if source_topic is None:
                    stats["topic_without_source"] += 1
                    continue
                new_topic = _provisional_topic(source_topic)
                target.add(new_topic)
                target_topics[new_topic.key] = new_topic
            if missing_keys:
                await target.flush()

            prepared: list[dict] = []
            for question, topic_key in planned:
                topic = target_topics.get(topic_key)
                if topic is None:
                    stats["skipped_no_topic"] += 1
                    continue
                prepared.append(_question_values(question, topic.id))

            stats["created_topics"] = sum(
                1 for key in missing_keys if key in source_topics
            )

            for start in range(0, len(prepared), BATCH_SIZE):
                batch = prepared[start : start + BATCH_SIZE]
                statement = (
                    pg_insert(Question)
                    .values(batch)
                    .on_conflict_do_nothing(index_elements=[Question.fingerprint])
                )
                result = await target.execute(statement)
                stats["inserted"] += result.rowcount or 0

            await target.commit()
            return stats
    finally:
        await source_engine.dispose()
        await target_engine.dispose()


async def main() -> None:
    args = _parser().parse_args()
    settings = get_settings()
    target_url = args.target_url or settings.database_url_unpooled
    if not target_url:
        raise SystemExit(
            "Не задан target URL: укажите --target-url или DATABASE_URL_UNPOOLED"
        )
    source_name = _safe_name(args.source_url)
    target_name = _safe_name(target_url)
    if source_name == target_name:
        raise SystemExit("Source и target совпадают: импорт не требуется")
    print("SOURCE", source_name)
    print("TARGET", target_name)
    stats = await import_questions(
        args.source_url,
        target_url,
        dry_run=args.dry_run,
    )
    print(f"Прочитано: {stats['read']}")
    print(f"Дубликатов: {stats['duplicate']}")
    print(f"Пропущено из-за отсутствия темы: {stats['missing_topic']}")
    print(f"Уникальных отсутствующих тем: {stats['missing_topic_keys']}")
    if args.dry_run:
        print(f"Будет создано тем: {stats['missing_topic_keys']}")
        print(f"Будет вставлено: {stats['would_insert']}")
        print(
            "Будет вставлено после создания тем: "
            f"{stats['would_insert_new_topic']}"
        )
    else:
        print(f"Создано тем: {stats['created_topics']}")
        print(f"Вставлено: {stats['inserted']}")
        print(f"Пропущено без темы: {stats['skipped_no_topic']}")


if __name__ == "__main__":
    asyncio.run(main())
