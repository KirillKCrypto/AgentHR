"""Тесты импорта банка вопросов между базами."""

from uuid import uuid4

from app.maintenance.import_questions import (
    _plan_import,
    _provisional_topic,
    _safe_name,
    _signature,
)
from app.models import Question, Topic
from app.services.questions import normalize_name


def _question(text: str, difficulty: int = 1) -> Question:
    return Question(topic_id=uuid4(), difficulty=difficulty, text=text)


def test_plan_import_skips_existing_and_source_duplicates() -> None:
    """Совпадение с target и дубль внутри source не попадают в план."""
    text = "Что такое GIL в Python?"
    existing = {_signature("python", 1, text)}
    rows = [
        (_question(text, 1), "python"),
        (_question(text, 1), "python"),
        (_question(text, 2), "python"),
    ]

    planned, missing, stats = _plan_import(
        rows, {"python": Topic(key="python", name="Python")}, existing
    )

    assert [question.difficulty for question, _ in planned] == [2]
    assert missing == set()
    assert stats["duplicate"] == 2
    assert stats["missing_topic_keys"] == 0


def test_plan_import_reports_missing_topics() -> None:
    """Отсутствующие темы собираются по ключу, вопросы не теряются."""
    rows = [
        (_question("Вопрос про Python"), "python"),
        (_question("Вопрос про Nginx"), "auto-nginx"),
        (_question("Ещё вопрос про Nginx"), "auto-nginx"),
    ]

    planned, missing, stats = _plan_import(
        rows, {"python": Topic(key="python", name="Python")}, set()
    )

    assert len(planned) == 3
    assert missing == {"auto-nginx"}
    assert stats["missing_topic"] == 2
    assert stats["missing_topic_keys"] == 1


def test_provisional_topic_copies_fields_from_source() -> None:
    """Тема из локальной БД становится provisional-темой с origin=import."""
    source = Topic(
        key="auto-nginx",
        name="Nginx",
        description="Веб-сервер",
        category="devops",
        aliases=["nginx server"],
        ontology_version=3,
        status="canonical",
    )

    topic = _provisional_topic(source)

    assert topic.key == "auto-nginx"
    assert topic.name == "Nginx"
    assert topic.description == "Веб-сервер"
    assert topic.category == "devops"
    assert topic.aliases == ["nginx server"]
    assert topic.ontology_version == 3
    assert topic.status == "provisional"
    assert topic.origin == "import"
    assert topic.is_auto_generated is True


def test_signature_normalizes_text_and_keeps_difficulty() -> None:
    """Подпись не зависит от регистра и лишних пробелов."""
    first = _signature("python", 2, "  Что   такое GIL? ")
    second = _signature("python", 2, "что такое gil?")

    assert first == second == ("python", 2, normalize_name("Что такое GIL?"))


def test_safe_name_hides_credentials() -> None:
    """В отчёт не попадает пароль из connection string."""
    name = _safe_name("postgresql://user:secret@db.example.com:5432/agenthr")

    assert name == "db.example.com/agenthr"
    assert "secret" not in name
