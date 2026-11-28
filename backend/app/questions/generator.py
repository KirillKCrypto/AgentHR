"""Генерация вопросов по теме онтологии через LLM."""

import logging
from typing import Any

from app.llm.base import ChatMessage, LLMError, LLMProvider
from app.models import Topic

logger = logging.getLogger(__name__)

SCHEMA_NAME = "interview_questions"

QUESTION_TYPES = (
    "theory",
    "scenario",
    "analytical",
    "diagnostic",
    "architectural",
)

QUESTION_TYPE_LABELS = {
    "theory": "теоретический: понимание концепции, принципа или термина",
    "scenario": "ситуационный: выбор действий в описанной рабочей ситуации",
    "analytical": "аналитический: сравнение решений, причин и последствий",
    "diagnostic": "диагностический: вероятная причина проблемы по текстовому описанию",
    "architectural": "архитектурный: компромиссы, ограничения и выбор решения",
}

DIFFICULTY_LABELS = {
    1: (
        "базовый: вспоминание термина или принципа, одна простая причинно-следственная связь"
    ),
    2: (
        "начальный практический: применение одного понятия в типовой ситуации, "
        "выбор очевидной последовательности действий"
    ),
    3: (
        "средний: анализ двух и более факторов, сравнение подходов и trade-offs "
        "без подсказок в формулировке"
    ),
    4: (
        "продвинутый: неоднозначная или неполная ситуация, поиск наиболее вероятной "
        "причины, оценка нескольких решений"
    ),
    5: (
        "экспертный: сложный production-сценарий, первопричина, ограничения, "
        "архитектурные компромиссы и план проверки гипотез"
    ),
}

QUESTIONS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["questions"],
    "properties": {
        "questions": {
            "type": "array",
            "minItems": 1,
            "maxItems": 8,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "text",
                    "question_type",
                    "competency",
                    "principle_key",
                    "expected_points",
                ],
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "Текст вопроса на русском, без кода и логов",
                    },
                    "question_type": {
                        "type": "string",
                        "enum": list(QUESTION_TYPES),
                    },
                    "competency": {
                        "type": "string",
                        "description": "Какую конкретную компетенцию проверяет вопрос",
                    },
                    "principle_key": {
                        "type": "string",
                        "description": (
                            "Короткий ключ проверяемого принципа, например "
                            "transaction_isolation или cache_invalidation"
                        ),
                    },
                    "expected_points": {
                        "type": "array",
                        "minItems": 3,
                        "maxItems": 6,
                        "items": {"type": "string"},
                        "description": "Что должен упомянуть сильный ответ, 3–6 пунктов",
                    },
                },
            },
        }
    },
}

BATCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["questions"],
    "properties": {
        "questions": {
            "type": "array",
            "minItems": 1,
            "maxItems": 20,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "slot",
                    "text",
                    "competency",
                    "principle_key",
                    "expected_points",
                ],
                "properties": {
                    "slot": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Номер слота из запроса",
                    },
                    "text": {
                        "type": "string",
                        "description": "Текст вопроса на русском, без кода и логов",
                    },
                    "competency": {
                        "type": "string",
                        "description": "Какую конкретную компетенцию проверяет вопрос",
                    },
                    "principle_key": {
                        "type": "string",
                        "description": "Короткий ключ проверяемого принципа",
                    },
                    "expected_points": {
                        "type": "array",
                        "minItems": 3,
                        "maxItems": 6,
                        "items": {"type": "string"},
                    },
                },
            },
        }
    },
}

SYSTEM_PROMPT = (
    "Ты — автор банка вопросов для проверки технических компетенций.\n"
    "Создавай вопросы, которые отличают понимание от угадывания.\n"
    "Разрешённые типы: theory, scenario, analytical, diagnostic, architectural.\n"
    "Правила:\n"
    "- Только текст: без фрагментов кода, stack trace, логов, SQL, дампов и команд.\n"
    "- Не используй шаблоны «Что такое X?», «Для чего используется Y?» и «Дайте определение».\n"
    "- Вопрос должен проверять одну конкретную компетенцию, а не набор терминов.\n"
    "- Формулировка не должна содержать ответ или ключевые слова, по которым его можно угадать.\n"
    "- Неправильные ответы позже должны быть правдоподобными; не создавай вопрос, "
    "где ответ очевиден по смыслу.\n"
    "- Сложность определяется типом рассуждения, а не длиной или наукообразием текста.\n"
    "- competency — короткое описание проверяемого навыка.\n"
    "- principle_key — короткий стабильный ключ принципа; не повторяй его внутри партии.\n"
    "- expected_points: 3–6 коротких пунктов, что должен сказать сильный кандидат.\n"
    "- Перед ответом самопроверь: вопрос решается только знанием темы, у него один "
    "однозначный ответ, он не повторяет другой вопрос партии.\n"
    "- Не упоминай онтологию, тесты, промпт и процесс генерации."
)


async def generate_questions(
    provider: LLMProvider,
    topic: Topic,
    difficulty: int,
    count: int,
    *,
    question_type: str = "theory",
    focus: str | None = None,
) -> list[dict[str, Any]]:
    """Возвращает вопросы по теме или пустой список при сбое LLM."""
    items = await generate_question_batch(
        provider,
        topic,
        [(difficulty, question_type)] * max(1, count),
        focus=focus,
    )
    return items[: max(1, count)]


async def generate_question_batch(
    provider: LLMProvider,
    topic: Topic,
    slots: list[tuple[int, str]],
    *,
    focus: str | None = None,
) -> list[dict[str, Any]]:
    """Генерирует вопросы для нескольких слотов «сложность + тип» одним вызовом."""
    if not slots:
        return []
    aliases = ", ".join(topic.aliases or ())
    focus_line = (
        f"Сделай вопросы уточняющими: кандидат упустил пункты: {focus}\n"
        if focus
        else ""
    )
    slot_lines = []
    for index, (difficulty, question_type) in enumerate(slots, start=1):
        type_key = question_type if question_type in QUESTION_TYPES else "theory"
        label = DIFFICULTY_LABELS.get(difficulty, DIFFICULTY_LABELS[3])
        slot_lines.append(
            f"{index}. тип={type_key} — {QUESTION_TYPE_LABELS[type_key]}; "
            f"сложность={difficulty}/5 — {label}"
        )
    prompt = (
        f"Тема: {topic.name}\n"
        f"Ключ: {topic.key}\n"
        f"Категория: {topic.category or 'не указана'}\n"
        f"Описание: {topic.description or '—'}\n"
        f"Синонимы: {aliases or '—'}\n"
        f"{focus_line}"
        "Составь ровно по одному вопросу на каждый слот ниже.\n"
        "Верни slot равным номеру слота. Тип и сложность бери из слота.\n"
        "Все вопросы партии должны проверять разные принципы.\n"
        "Слоты:\n" + "\n".join(slot_lines)
    )
    try:
        result = await provider.generate_structured(
            [ChatMessage("system", SYSTEM_PROMPT), ChatMessage("user", prompt)],
            BATCH_SCHEMA,
            schema_name=SCHEMA_NAME,
        )
    except LLMError as exc:
        logger.warning("Генерация вопросов для %s недоступна: %s", topic.key, exc)
        return []
    except Exception:
        logger.exception("Генерация вопросов для %s завершилась ошибкой", topic.key)
        return []

    data = result.data
    if not isinstance(data, dict):
        return []
    raw_questions = data.get("questions")
    if not isinstance(raw_questions, list):
        return []

    parsed: list[dict[str, Any]] = []
    used_slots: set[int] = set()
    for order, item in enumerate(raw_questions, start=1):
        if not isinstance(item, dict):
            continue
        slot_number = item.get("slot")
        if not isinstance(slot_number, int) or not 1 <= slot_number <= len(slots):
            slot_number = order
        if slot_number in used_slots or not 1 <= slot_number <= len(slots):
            continue
        used_slots.add(slot_number)
        difficulty, question_type = slots[slot_number - 1]
        parsed.append(
            {
                **item,
                "slot": slot_number,
                "difficulty": difficulty,
                "question_type": question_type,
            }
        )
        if len(parsed) >= len(slots):
            break
    return parsed

