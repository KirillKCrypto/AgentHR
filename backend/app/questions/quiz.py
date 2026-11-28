"""Ленивая генерация вариантов ответа для вопросов банка."""

import asyncio
import logging
import random
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.base import ChatMessage, LLMError, LLMProvider
from app.models import Question

logger = logging.getLogger(__name__)

SCHEMA_NAME = "quiz_options"
OPTIONS_PER_QUESTION = 4
MAX_GENERATION_ATTEMPTS = 2
OPTIONS_CHUNK_SIZE = 2
MAX_CORRECT_LENGTH_RATIO = 1.2
MAX_OPTION_LENGTH = 160
MIN_OPTION_LENGTH = 5
EXPLANATION_MIN_LENGTH = 120
EXPLANATION_MARKERS = (
    "почему верно",
    "почему остальные",
    "принцип",
)
BAD_OPTION_MARKERS = (
    "все вышеперечисленное",
    "все перечисленное",
    "ни один из",
    "оба варианта",
    "все варианты",
    "всегда",
    "никогда",
    "только",
    "любой из",
    "очевидно",
    "невозможно",
)

QUIZ_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["items"],
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["number", "options", "correct_index", "explanation"],
                "properties": {
                    "number": {
                        "type": "integer",
                        "description": "Номер вопроса из промпта, начиная с 1",
                    },
                    "options": {
                        "type": "array",
                        "minItems": OPTIONS_PER_QUESTION,
                        "maxItems": OPTIONS_PER_QUESTION,
                        "items": {"type": "string"},
                    },
                    "correct_index": {"type": "integer", "minimum": 0, "maximum": 3},
                    "explanation": {"type": "string"},
                },
            },
        }
    },
}

SYSTEM_PROMPT = (
    "Ты составляешь тест с одним правильным ответом по техническим вопросам.\n"
    "Для каждого вопроса придумай 4 коротких варианта ответа: один правильный и три "
    "правдоподобных неправильных.\n"
    "Правила:\n"
    "- Варианты на русском, без «все вышеперечисленное» и «ни один».\n"
    "- Все 4 варианта примерно одинаковой длины: 40–90 символов, разница не больше 20%.\n"
    "- Правильный ответ не должен быть длиннее или подробнее остальных.\n"
    "- Не добавляй в правильный ответ лишние уточнения, которых нет в дистракторах.\n"
    "- Неправильные варианты должны быть такими же конкретными, как правильный.\n"
    "- Не используй слова-подсказки: «всегда», «никогда», «только», «оба варианта».\n"
    "- correct_index — индекс правильного варианта от 0 до 3.\n"
    "- Ставь правильный ответ на разные позиции, не всегда первым.\n"
    "- explanation строго из трёх частей на отдельных строках:\n"
    "  «Почему верно: …»\n"
    "  «Почему остальные неверны: …»\n"
    "  «Принцип: …»\n"
    "- В explanation объясни, почему неверен каждый дистрактор, и назови технический принцип.\n"
    "- Каждая часть explanation — одно короткое предложение; весь текст не длиннее 600 символов.\n"
    "- Верни ровно по одному элементу на каждый вопрос, number совпадает с номером."
)


class QuizError(ValueError):
    """Не удалось подготовить варианты ответа."""


def options_are_balanced(options: list[str], correct: int) -> bool:
    """Проверяет, что правильный ответ не выделяется длиной или маркером."""
    if len(options) != OPTIONS_PER_QUESTION or len(set(options)) != OPTIONS_PER_QUESTION:
        return False
    if not 0 <= correct < OPTIONS_PER_QUESTION:
        return False
    cleaned = [option.strip() for option in options]
    lengths = [len(option) for option in cleaned]
    if any(length < MIN_OPTION_LENGTH or length > MAX_OPTION_LENGTH for length in lengths):
        return False
    correct_length = lengths[correct]
    distractor_lengths = [
        length for index, length in enumerate(lengths) if index != correct
    ]
    if correct_length > max(distractor_lengths):
        return False
    average_distractor = sum(distractor_lengths) / len(distractor_lengths)
    if correct_length > average_distractor * MAX_CORRECT_LENGTH_RATIO:
        return False
    lowered = [option.lower() for option in cleaned]
    return not any(
        marker in option for option in lowered for marker in BAD_OPTION_MARKERS
    )


def explanation_is_usable(text: str | None) -> bool:
    """Объяснение должно содержать три обязательные части."""
    if not text:
        return False
    lowered = text.lower()
    return len(text.strip()) >= EXPLANATION_MIN_LENGTH and all(
        marker in lowered for marker in EXPLANATION_MARKERS
    )


def correct_option_has_clue(question_text: str, options: list[str], correct: int) -> bool:
    """Правильный ответ не должен дословно повторять вопрос."""
    if not 0 <= correct < len(options):
        return False
    normalized_question = " ".join(question_text.lower().split())
    normalized_correct = " ".join(options[correct].lower().split())
    return len(normalized_correct) >= 8 and normalized_correct in normalized_question


def _has_balanced_options(question: Question) -> bool:
    """Есть ли у вопроса сбалансированные варианты и полное объяснение."""
    options = [str(option) for option in question.options or []]
    correct = question.correct_option
    return (
        correct is not None
        and options_are_balanced(options, correct)
        and not correct_option_has_clue(question.text, options, correct)
        and explanation_is_usable(question.explanation)
    )


async def ensure_quiz_options(
    session: AsyncSession,
    provider: LLMProvider,
    questions: list[Question],
) -> None:
    """Заполняет или перегенерирует варианты ответа.

    Старые варианты тоже проверяются: LLM часто делала правильный ответ
    самым длинным, поэтому такие вопросы нельзя оставлять в банке.
    """
    pending = [question for question in questions if not _has_balanced_options(question)]
    if not pending:
        return

    fallback_candidates: dict[int, tuple[Question, list[str], int, str | None]] = {}
    accepted_strict: set[int] = set()

    for attempt in range(MAX_GENERATION_ATTEMPTS):
        try:
            generated = await _request_options_chunked(
                provider, pending, retry=attempt > 0
            )
        except LLMError:
            raise
        except Exception as exc:
            raise QuizError("Не удалось подготовить варианты ответов") from exc

        still_pending: list[Question] = []
        for question in pending:
            item = generated.get(id(question))
            if item is None:
                still_pending.append(question)
                continue
            options = [str(option).strip() for option in item.get("options") or []]
            correct = item.get("correct_index")
            if (
                not isinstance(correct, int)
                or len(options) != OPTIONS_PER_QUESTION
                or not 0 <= correct < OPTIONS_PER_QUESTION
            ):
                still_pending.append(question)
                continue
            options, correct = shuffle_options(options, correct)
            explanation = str(item.get("explanation") or "").strip()[:900] or None
            fallback_candidates[id(question)] = (
                question,
                options,
                correct,
                explanation,
            )
            if (
                not options_are_balanced(options, correct)
                or correct_option_has_clue(question.text, options, correct)
                or not explanation_is_usable(explanation)
            ):
                # Структурно корректный вариант не повторяем: одна лишняя
                # попытка удваивает время старта теста.
                continue
            question.options = options
            question.correct_option = correct
            question.explanation = explanation
            accepted_strict.add(id(question))
        pending = still_pending
        if not pending:
            break

    if pending:
        raise QuizError(
            "Не удалось подготовить сбалансированные варианты ответов "
            "с одинаковой длиной"
        )

    fallback_used = 0
    for question_id, (question, options, correct, explanation) in (
        fallback_candidates.items()
    ):
        if question_id in accepted_strict:
            continue
        question.options = options
        question.correct_option = correct
        question.explanation = explanation
        fallback_used += 1
    if fallback_used:
        logger.warning(
            "Варианты ответов для %s вопросов приняты без строгой проверки "
            "длины или объяснения",
            fallback_used,
        )
    await session.flush()


async def _request_options_chunked(
    provider: LLMProvider,
    questions: list[Question],
    *,
    retry: bool = False,
) -> dict[int, dict[str, Any]]:
    """Запрашивает варианты параллельными чанками, чтобы уложиться в таймаут."""
    chunks = [
        questions[index : index + OPTIONS_CHUNK_SIZE]
        for index in range(0, len(questions), OPTIONS_CHUNK_SIZE)
    ]
    results = await asyncio.gather(
        *(
            _request_options(provider, chunk, retry=retry)
            for chunk in chunks
        )
    )
    merged: dict[int, dict[str, Any]] = {}
    for result in results:
        merged.update(result)
    return merged


async def _request_options(
    provider: LLMProvider,
    questions: list[Question],
    *,
    retry: bool = False,
) -> dict[int, dict[str, Any]]:
    """Запрашивает варианты и возвращает их по id вопроса."""
    prompt_lines = [
        "Составь варианты ответа для вопросов ниже.",
        "Формат: номер — вопрос; эталонные пункты помогают понять правильный ответ.",
        "",
    ]
    if retry:
        prompt_lines.extend(
            [
                (
                    "Предыдущая попытка была отклонена: правильный ответ оказался "
                    "длиннее остальных или варианты слишком различались по длине."
                ),
                "Сделай все четыре варианта одной длины и одной степени детализации.",
                "",
            ]
        )
    for index, question in enumerate(questions, start=1):
        points = "; ".join(str(item) for item in (question.expected_points or []))
        question_type = getattr(question, "question_type", "theory")
        difficulty = getattr(question, "difficulty", 3)
        competency = getattr(question, "competency", "")
        prompt_lines.append(
            f"{index}. [{question_type}, сложность {difficulty}/5] "
            f"{question.text}"
        )
        if competency:
            prompt_lines.append(f"   Компетенция: {competency}")
        if points:
            prompt_lines.append(f"   Эталонные пункты: {points}")

    result = await provider.generate_structured(
        [ChatMessage("system", SYSTEM_PROMPT), ChatMessage("user", "\n".join(prompt_lines))],
        QUIZ_SCHEMA,
        schema_name=SCHEMA_NAME,
    )
    data = result.data
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise QuizError("LLM вернула некорректный формат вариантов")
    by_number: dict[int, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        number = item.get("number")
        if isinstance(number, int) and 1 <= number <= len(questions):
            by_number[number] = item
    return {
        id(question): by_number[index]
        for index, question in enumerate(questions, start=1)
        if index in by_number
    }


def shuffle_options(
    options: list[str],
    correct: int,
    *,
    rng: random.Random | None = None,
) -> tuple[list[str], int]:
    """Перемешивает варианты и возвращает новый индекс правильного.

    LLM часто ставит правильный ответ первым, поэтому позицию нельзя оставлять
    на усмотрение модели.
    """
    correct_text = options[correct]
    shuffled = list(options)
    (rng or random.SystemRandom()).shuffle(shuffled)
    return shuffled, shuffled.index(correct_text)


async def shuffle_existing_options(session: AsyncSession) -> int:
    """Перемешивает уже сохранённые варианты, если они были сгенерированы раньше."""
    questions = (
        await session.scalars(
            select(Question).where(Question.correct_option.is_not(None))
        )
    ).all()
    rng = random.SystemRandom()
    for question in questions:
        options = [str(option) for option in question.options or []]
        correct = question.correct_option
        if len(options) != OPTIONS_PER_QUESTION or correct is None:
            continue
        question.options, question.correct_option = shuffle_options(options, correct, rng=rng)
    await session.flush()
    return len(questions)
