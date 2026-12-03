"""Каталог курсов и вспомогательные правила roadmap."""

from app.ontology.topics import ONTOLOGY_TOPICS
from app.services.roadmap import (
    _course_level,
    _fallback_materials,
    _generate_focus_explanations,
    _hours_for_topic,
    _select_courses,
    load_catalog,
)
from tests.conftest import SchemaStubProvider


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
            assert entry["format"] in {"course", "docs", "book", "video", "search"}


def test_every_ontology_topic_has_materials() -> None:
    """Даже без записи в каталоге тема получает поисковые материалы."""
    for topic in ONTOLOGY_TOPICS:
        materials, documentation = _select_courses(topic.key, topic.name, 50)
        assert materials, topic.key
        assert all(material["url"].startswith(("https://", "http://")) for material in materials)
        if documentation is not None:
            assert documentation.startswith(("https://", "http://"))


def test_unknown_topic_gets_fallback_search_links() -> None:
    """Неизвестная auto-тема не остаётся без материалов."""
    materials = _fallback_materials("Отладка и устранение ошибок", 40)

    assert len(materials) == 3
    assert {material["provider"] for material in materials} == {
        "YouTube",
        "Stepik",
        "Coursera",
    }
    assert all(material["verified"] is False for material in materials)
    assert "search_query" in materials[0]["url"]


def test_course_level_follows_score() -> None:
    """Слабый навык получает beginner, средний — middle, сильный — advanced."""
    assert _course_level(20) == "beginner"
    assert _course_level(55) == "middle"
    assert _course_level(90) == "advanced"


def test_hours_fall_back_without_courses() -> None:
    """Без курса остаётся реалистичная оценка времени."""
    assert _hours_for_topic([]) == (4, 6)


async def test_llm_focus_explanations_are_merged() -> None:
    """LLM-объяснения попадают в снимок roadmap."""
    provider = SchemaStubProvider(
        {
            "roadmap_focus": {
                "topics": [
                    {
                        "topic_key": "python",
                        "why": "В ответе не хватило GIL и asyncio.",
                        "focus": ["Разобрать GIL", "Отработать asyncio"],
                        "check": "Объяснить, где GIL влияет на производительность.",
                    }
                ]
            }
        }
    )
    snapshot = {
        "phases": [
            {
                "items": [
                    {
                        "topic_key": "python",
                        "topic_name": "Python",
                        "score": 40,
                        "focus": ["старый пункт"],
                    }
                ]
            }
        ]
    }

    changed = await _generate_focus_explanations(provider, snapshot)  # type: ignore[arg-type]

    assert changed is True
    item = snapshot["phases"][0]["items"][0]
    assert item["why"].startswith("В ответе")
    assert item["focus"] == ["Разобрать GIL", "Отработать asyncio"]
    assert "GIL" in item["check"]
    assert snapshot["focus_generated_at"]
