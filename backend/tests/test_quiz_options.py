"""Качество вариантов ответа: правильный ответ не должен быть длиннее."""

from types import SimpleNamespace
from typing import Any

import pytest

from app.llm.base import StructuredResult
from app.questions.quiz import (
    QuizError,
    ensure_quiz_options,
    explanation_is_usable,
    options_are_balanced,
)


class SequenceProvider:
    """Провайдер, отдающий заранее заданные ответы по очереди."""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = list(responses)
        self.calls: list[str] = []

    async def generate_structured(
        self,
        messages,
        schema,
        *,
        schema_name: str = "result",
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> StructuredResult:
        self.calls.append(schema_name)
        return StructuredResult(data=self.responses.pop(0))


class FakeSession:
    """Заглушка сессии: flush не требуется."""

    async def flush(self) -> None:
        return None


def _question() -> Any:
    return SimpleNamespace(
        text="Как работает Python?",
        expected_points=["интерпретатор"],
        options=[],
        correct_option=None,
        explanation=None,
    )


def _item(options: list[str], correct: int) -> dict[str, Any]:
    return {
        "number": 1,
        "options": options,
        "correct_index": correct,
        "explanation": (
            "Почему верно: ответ A описывает корректный принцип. "
            "Почему остальные неверны: B, C и D содержат неверные допущения. "
            "Принцип: проверяется понимание причинно-следственной связи."
        ),
    }


def test_options_are_balanced_rejects_long_correct_answer() -> None:
    """Длинный правильный ответ — это подсказка, а не проверка знаний."""
    options = [
        "Короткий",
        "Другой",
        "Третий",
        "Очень длинный правильный ответ с лишними подробностями",
    ]
    assert options_are_balanced(options, 3) is False


def test_options_are_balanced_accepts_equal_length() -> None:
    """Варианты одной длины проходят проверку."""
    options = [
        "Использует интерпретатор",
        "Компилирует в байткод",
        "Работает через JIT",
        "Выполняет виртуальная машина",
    ]
    assert options_are_balanced(options, 0) is True


def test_options_are_balanced_rejects_hint_markers() -> None:
    """Подсказки в вариантах недопустимы."""
    options = [
        "Всегда использует интерпретатор",
        "Компилирует в байткод",
        "Работает через JIT",
        "Выполняет виртуальная машина",
    ]
    assert options_are_balanced(options, 0) is False


def test_explanation_requires_three_parts() -> None:
    """Короткое объяснение не принимается."""
    assert explanation_is_usable("Коротко") is False
    assert explanation_is_usable(
        "Почему верно: A соответствует принципу. "
        "Почему остальные неверны: B, C и D искажают порядок. "
        "Принцип: интерпретатор выполняет байткод."
    ) is True


async def test_ensure_quiz_options_accepts_structural_fallback() -> None:
    """Структурно корректные варианты не вызывают вторую генерацию."""
    provider = SequenceProvider(
        [
            {
                "items": [
                    _item(
                        [
                            "Короткий",
                            "Другой",
                            "Третий",
                            "Очень длинный правильный ответ с подробностями",
                        ],
                        3,
                    )
                ]
            }
        ]
    )
    question = _question()
    await ensure_quiz_options(FakeSession(), provider, [question])

    assert provider.calls == ["quiz_options"]
    assert question.correct_option is not None
    assert question.options[question.correct_option].startswith("Очень длинный")


async def test_ensure_quiz_options_accepts_fallback_after_retry() -> None:
    """Даже при повторе структурно корректный вариант не теряется."""
    biased = {
        "items": [
            _item(
                [
                    "Короткий",
                    "Другой",
                    "Третий",
                    "Очень длинный правильный ответ с подробностями",
                ],
                3,
            )
        ]
    }
    provider = SequenceProvider([biased, biased])
    question = _question()
    await ensure_quiz_options(FakeSession(), provider, [question])

    assert question.correct_option is not None
    assert question.options


async def test_ensure_quiz_options_raises_without_structural_candidate() -> None:
    """Без четырёх вариантов тест не отдаётся."""
    broken = {
        "items": [
            {
                "number": 1,
                "options": ["только один"],
                "correct_index": 9,
                "explanation": "нет",
            }
        ]
    }
    provider = SequenceProvider([broken, broken])
    with pytest.raises(QuizError):
        await ensure_quiz_options(FakeSession(), provider, [_question()])
