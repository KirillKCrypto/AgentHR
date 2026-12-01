"""Каталог курсов и вспомогательные правила roadmap."""

from app.services.roadmap import _course_level, _hours_for_topic, load_catalog


def test_course_catalog_is_valid() -> None:
    """Все записи каталога пригодны для отображения и ссылок."""
    catalog = load_catalog()

    assert "python" in catalog
    assert "kafka" in catalog
    for topic_key, entries in catalog.items():
        assert entries, topic_key
        for entry in entries:
            assert entry["title"]
            assert entry["provider"]
            assert entry["url"].startswith(("https://", "http://"))
            assert entry["language"] in {"ru", "en"}
            assert isinstance(entry["free"], bool)
            assert entry["hours"] > 0
            assert entry["level"] in {"beginner", "middle", "advanced"}
            assert entry["format"] in {"course", "docs", "book"}


def test_course_level_follows_score() -> None:
    """Слабый навык получает beginner, средний — middle, сильный — advanced."""
    assert _course_level(20) == "beginner"
    assert _course_level(55) == "middle"
    assert _course_level(90) == "advanced"


def test_hours_fall_back_without_courses() -> None:
    """Без курса остаётся реалистичная оценка времени."""
    assert _hours_for_topic([]) == (4, 6)
