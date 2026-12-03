"""Roadmap подготовки после интервью.

Снимок строится при завершении интервью. При каждом открытии отчёта
поверх снимка накладывается текущий подтверждённый уровень и результаты
тестов: темы получают статус done/in_progress/stale, а оставшиеся часы
пересчитываются. Исходный анализ ответов и подобранные курсы не меняются.
"""

import asyncio
import json
import logging
import math
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.base import ChatMessage, LLMProvider
from app.models import (
    InterviewSession,
    InterviewTurn,
    Topic,
    UserSkillState,
    Vacancy,
    VacancySkill,
)
from app.ontology.topics import ONTOLOGY_TOPICS
from app.services.learning_topics import NON_LEARNING_TOPIC_KEYS
from app.services.normalization import normalize_name

logger = logging.getLogger(__name__)

CATALOG_PATH = Path(__file__).resolve().parents[1] / "data" / "courses.json"
HOURS_PER_WEEK = 6
SNAPSHOT_VERSION = 1
MAX_FIRST_PHASE_ITEMS = 3

_PHASE_META = {
    "must_have": (
        "Закрыть обязательное",
        "Сначала требования must_have, которые блокируют подтверждённую готовность.",
    ),
    "weak": (
        "Подтянуть слабые темы",
        "Остальные темы с оценкой ниже 70 и высоким весом в вакансии.",
    ),
    "coverage": (
        "Расширить покрытие",
        "Незатронутые темы вакансии и требования с меньшим весом.",
    ),
    "verify": (
        "Проверить прогресс",
        "Повторные тесты и интервью после закрытия тем.",
    ),
}

# Стабильная документация для тем, которых нет в курируемом каталоге,
# и для тем каталога без отдельной docs-записи.
_DOCS_BY_TOPIC: dict[str, str] = {
    "python": "https://docs.python.org/3/",
    "java": "https://dev.java/learn/",
    "csharp": "https://learn.microsoft.com/dotnet/csharp/",
    "cpp": "https://en.cppreference.com/w/",
    "javascript": "https://developer.mozilla.org/ru/docs/Web/JavaScript",
    "typescript": "https://www.typescriptlang.org/docs/handbook/intro.html",
    "r": "https://www.r-project.org/other-docs.html",
    "swift": "https://docs.swift.org/swift-book/",
    "oop": "https://refactoring.guru/ru/design-patterns",
    "algorithms": "https://cp-algorithms.com/",
    "http_api": "https://developer.mozilla.org/en-US/docs/Web/HTTP",
    "system_design": "https://github.com/donnemartin/system-design-primer",
    "microservices": "https://microservices.io",
    "sql": "https://www.postgresql.org/docs/current/tutorial.html",
    "databases": "https://www.postgresql.org/docs/current/",
    "postgresql": "https://www.postgresql.org/docs/current/",
    "mysql": "https://dev.mysql.com/doc/",
    "mssql": "https://learn.microsoft.com/sql/",
    "oracle": "https://docs.oracle.com/en/database/",
    "mongodb": "https://www.mongodb.com/docs/manual/",
    "redis": "https://redis.io/docs/latest/",
    "data_engineering": "https://github.com/DataTalksClub/data-engineering-zoomcamp",
    "etl": "https://en.wikipedia.org/wiki/Extract,_transform,_load",
    "kafka": "https://kafka.apache.org/documentation/",
    "spark": "https://spark.apache.org/docs/latest/",
    "pyspark": "https://spark.apache.org/docs/latest/api/python/",
    "hadoop": "https://hadoop.apache.org/docs/current/",
    "hive": "https://cwiki.apache.org/confluence/display/Hive/Home",
    "statistics": "https://www.khanacademy.org/math/statistics-probability",
    "data_analysis": "https://pandas.pydata.org/docs/user_guide/",
    "data_visualization": "https://matplotlib.org/stable/users/index.html",
    "data_science": "https://www.datasciencecentral.com/",
    "ab_testing": "https://www.evanmiller.org/ab-testing/",
    "tableau": "https://help.tableau.com/current/guides/get-started/",
    "power_bi": "https://learn.microsoft.com/power-bi/",
    "ml": "https://scikit-learn.org/stable/user_guide.html",
    "deep_learning": "https://www.deeplearningbook.org",
    "nlp": "https://huggingface.co/learn/nlp-course",
    "computer_vision": "https://opencv.org/university/",
    "feature_engineering": "https://scikit-learn.org/stable/modules/preprocessing.html",
    "random_forest": "https://scikit-learn.org/stable/modules/ensemble.html",
    "sklearn": "https://scikit-learn.org/stable/user_guide.html",
    "tensorflow": "https://www.tensorflow.org/tutorials",
    "pytorch": "https://pytorch.org/tutorials/",
    "keras": "https://keras.io/guides/",
    "xgboost": "https://xgboost.readthedocs.io/",
    "lightgbm": "https://lightgbm.readthedocs.io/",
    "catboost": "https://catboost.ai/docs/",
    "numpy": "https://numpy.org/doc/stable/user/quickstart.html",
    "pandas": "https://pandas.pydata.org/docs/user_guide/",
    "matplotlib": "https://matplotlib.org/stable/",
    "seaborn": "https://seaborn.pydata.org/",
    "jupyter": "https://jupyter.org/documentation",
    "linux": "https://linuxjourney.com",
    "git": "https://git-scm.com/doc",
    "github": "https://docs.github.com/",
    "cicd": "https://docs.github.com/en/actions",
    "code_review": "https://google.github.io/eng-practices/review/",
    "ansible": "https://docs.ansible.com/",
    "terraform": "https://developer.hashicorp.com/terraform/docs",
    "devops": "https://roadmap.sh/devops",
    "cloud": "https://aws.amazon.com/what-is/cloud-computing/",
    "aws": "https://docs.aws.amazon.com/",
    "azure": "https://learn.microsoft.com/azure/",
    "gcp": "https://cloud.google.com/docs",
    "html": "https://developer.mozilla.org/ru/docs/Web/HTML",
    "css": "https://developer.mozilla.org/ru/docs/Web/CSS",
    "react": "https://react.dev/learn",
    "nodejs": "https://nodejs.org/en/learn",
    "django": "https://docs.djangoproject.com/en/stable/",
    "flask": "https://flask.palletsprojects.com/",
    "fastapi": "https://fastapi.tiangolo.com/",
    "ios": "https://developer.apple.com/documentation/ios-ipados",
    "swiftui": "https://developer.apple.com/documentation/swiftui",
    "testing": "https://docs.pytest.org/en/stable/",
    "excel": "https://support.microsoft.com/excel",
    "office": "https://support.microsoft.com/office",
    "outlook": "https://support.microsoft.com/outlook",
    "powerpoint": "https://support.microsoft.com/powerpoint",
    "word": "https://support.microsoft.com/word",
    "ms_project": "https://support.microsoft.com/project",
    "project_management": "https://www.pmi.org/",
    "hrm": "https://www.shrm.org/",
    "autocad": "https://help.autodesk.com/view/ACD/2024/ENU/",
    "civil3d": "https://help.autodesk.com/view/CIV3D/2024/ENU/",
    "etabs": "https://docs.csiamerica.com/",
    "solidworks": "https://help.solidworks.com/",
    "ccna": "https://www.cisco.com/c/en/us/training-exams/training.html",
}


@lru_cache(maxsize=1)
def _topic_name_index() -> dict[str, str]:
    """Нормализованное имя/алиас -> canonical key."""
    index: dict[str, str] = {}
    for topic in ONTOLOGY_TOPICS:
        for text in topic.alias_texts():
            index.setdefault(normalize_name(text), topic.key)
    return index


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, list[dict[str, Any]]]:
    """Читает каталог курсов и отбрасывает некорректные записи."""
    try:
        raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    catalog: dict[str, list[dict[str, Any]]] = {}
    for key, entries in raw.items():
        if not isinstance(entries, list):
            continue
        valid = [item for item in entries if _valid_course(item)]
        if valid:
            catalog[str(key)] = valid
    return catalog


def _valid_course(value: Any) -> bool:
    """Минимальная проверка записи каталога."""
    if not isinstance(value, dict):
        return False
    return (
        isinstance(value.get("title"), str)
        and isinstance(value.get("provider"), str)
        and isinstance(value.get("url"), str)
        and value["url"].startswith(("https://", "http://"))
        and value.get("language") in {"ru", "en"}
        and isinstance(value.get("free"), bool)
        and isinstance(value.get("hours"), (int, float))
        and value.get("level") in {"beginner", "middle", "advanced"}
        and value.get("format") in {"course", "docs", "book", "video", "search"}
    )


def _target_level(vacancy_level: str | None, score: float | None) -> str:
    if vacancy_level:
        return vacancy_level
    value = score or 0
    if value < 45:
        return "junior"
    if value < 70:
        return "middle"
    if value < 85:
        return "senior"
    return "lead"


def _course_level(score: float | None) -> str:
    value = score or 0
    if value < 40:
        return "beginner"
    if value <= 70:
        return "middle"
    return "advanced"


def _select_courses(
    topic_key: str,
    topic_name: str,
    score: float | None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Подбирает материалы по ключу, названию или алиасу.

    Для неизвестной темы возвращает поисковые ссылки, чтобы roadmap никогда
    не оставался без материалов.
    """
    catalog = load_catalog()
    lookup_key = topic_key if topic_key in catalog else None
    if lookup_key is None:
        canonical = _topic_name_index().get(normalize_name(topic_name))
        if canonical in catalog:
            lookup_key = canonical
    entries = catalog.get(lookup_key, []) if lookup_key else []
    docs = _DOCS_BY_TOPIC.get(lookup_key or topic_key)
    if not entries:
        return _fallback_materials(topic_name, score), docs

    level = _course_level(score)
    matched = [item for item in entries if item["level"] == level]
    selected = (matched or entries)[:2]
    materials = []
    for item in selected:
        material = dict(item)
        material.setdefault("verified", True)
        materials.append(material)
        if item.get("format") == "docs":
            docs = item["url"]
    return materials, docs


def _fallback_materials(
    topic_name: str,
    score: float | None,
) -> list[dict[str, Any]]:
    """Поисковые ссылки, если в каталоге нет проверенных материалов."""
    query = quote_plus(topic_name)
    cyrillic = any("а" <= char.lower() <= "я" for char in topic_name)
    language = "ru" if cyrillic else "en"
    suffix = " уроки" if cyrillic else " tutorial"
    level = _course_level(score)
    return [
        {
            "title": f"YouTube: {topic_name}",
            "provider": "YouTube",
            "url": f"https://www.youtube.com/results?search_query={query}{quote_plus(suffix)}",
            "language": language,
            "free": True,
            "hours": 2,
            "level": level,
            "format": "video",
            "verified": False,
        },
        {
            "title": f"Stepik: {topic_name}",
            "provider": "Stepik",
            "url": f"https://stepik.org/catalog?query={query}",
            "language": "ru",
            "free": True,
            "hours": 4,
            "level": level,
            "format": "search",
            "verified": False,
        },
        {
            "title": f"Coursera: {topic_name}",
            "provider": "Coursera",
            "url": f"https://www.coursera.org/search?query={query}",
            "language": "en",
            "free": False,
            "hours": 6,
            "level": level,
            "format": "search",
            "verified": False,
        },
    ]


def _clean_points(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return [str(value).strip() for value in values if str(value).strip()]


def _priority(
    score: float | None,
    missed_count: int,
    weight: float,
    max_weight: float,
    criticality: str,
) -> float:
    missed_ratio = min(1.0, missed_count / 5)
    weight_ratio = weight / max_weight if max_weight > 0 else 0.0
    critical_bonus = 1.0 if criticality == "must_have" else 0.5
    return round(
        0.40 * (100 - (score or 0)) / 100
        + 0.20 * missed_ratio
        + 0.25 * weight_ratio
        + 0.15 * critical_bonus,
        4,
    )


def _hours_for_topic(courses: list[dict[str, Any]]) -> tuple[int, int]:
    hours = [
        float(item["hours"])
        for item in courses
        if item.get("format") == "course"
    ]
    if not hours:
        return 4, 6
    return max(2, round(min(hours) * 1.1)), max(4, round(max(hours) + 2))


async def build_roadmap_snapshot(
    session: AsyncSession,
    interview: InterviewSession,
) -> dict[str, Any]:
    """Собирает неизменяемый снимок roadmap на момент завершения интервью."""
    rows = (
        await session.execute(
            select(InterviewTurn, Topic)
            .join(Topic, Topic.id == InterviewTurn.topic_id)
            .where(InterviewTurn.session_id == interview.id)
            .order_by(InterviewTurn.position)
        )
    ).all()

    topic_data: dict[str, dict[str, Any]] = {}
    for turn, topic in rows:
        if turn.status != "answered" or turn.score is None:
            continue
        entry = topic_data.setdefault(
            topic.key,
            {
                "topic_key": topic.key,
                "topic_name": topic.name,
                "scores": [],
                "missed": set(),
                "feedback": [],
            },
        )
        entry["scores"].append(float(turn.score))
        entry["missed"].update(_clean_points(turn.missed_points))
        if turn.feedback:
            entry["feedback"].append(str(turn.feedback))

    skill_by_key: dict[str, VacancySkill] = {}
    vacancy = None
    if interview.vacancy_id is not None:
        vacancy = await session.get(Vacancy, interview.vacancy_id)
        skill_rows = (
            await session.execute(
                select(VacancySkill, Topic)
                .join(Topic, Topic.id == VacancySkill.topic_id)
                .where(VacancySkill.vacancy_id == interview.vacancy_id)
            )
        ).all()
        for skill, topic in skill_rows:
            if topic.key not in NON_LEARNING_TOPIC_KEYS:
                skill_by_key[topic.key] = skill

    # Незатронутые темы вакансии: они тоже должны попасть в roadmap.
    for topic_key, skill in skill_by_key.items():
        if topic_key not in topic_data:
            topic = await session.scalar(select(Topic).where(Topic.key == topic_key))
            if topic is not None:
                topic_data[topic_key] = {
                    "topic_key": topic.key,
                    "topic_name": topic.name,
                    "scores": [],
                    "missed": set(),
                    "feedback": [],
                }

    max_weight = max((skill.weight for skill in skill_by_key.values()), default=1.0)
    items: list[dict[str, Any]] = []
    strengths: list[str] = []
    for entry in topic_data.values():
        score = (
            sum(entry["scores"]) / len(entry["scores"])
            if entry["scores"]
            else None
        )
        if score is not None and score >= 70:
            strengths.append(entry["topic_name"])
            continue
        skill = skill_by_key.get(entry["topic_key"])
        required = skill.required_level if skill is not None else 70
        criticality = skill.criticality if skill is not None else "must_have"
        weight = skill.weight if skill is not None else 1.0
        missed = sorted(entry["missed"])
        courses, documentation = _select_courses(
            entry["topic_key"], entry["topic_name"], score
        )
        hours_min, hours_max = _hours_for_topic(courses)
        if missed:
            reason = "Упущено: " + "; ".join(missed[:3])
        elif score is None:
            reason = "Тема не проверялась в интервью."
        else:
            reason = "Оценка ниже целевого уровня."
        focus = missed[:3] or [
            "Повторить ключевые понятия темы",
            "Разобрать типовые вопросы",
            "Пройти тест и подтвердить уровень",
        ]
        phase = (
            "must_have"
            if criticality == "must_have"
            else ("coverage" if score is None else "weak")
        )
        items.append(
            {
                "topic_key": entry["topic_key"],
                "topic_name": entry["topic_name"],
                "score": round(score, 1) if score is not None else None,
                "target_level": max(70, required),
                "reason": reason,
                "focus": focus,
                "feedback": " ".join(entry["feedback"][-2:])[:1200],
                "courses": courses,
                "documentation_url": documentation,
                "hours_min": hours_min,
                "hours_max": hours_max,
                "priority": _priority(score, len(missed), weight, max_weight, criticality),
                "phase": phase,
                "success_criteria": f"Тест не ниже 70 и подтверждённый уровень не ниже {max(70, required)}.",
            }
        )

    items.sort(key=lambda item: item["priority"], reverse=True)
    first_phase = [item for item in items if item["phase"] == "must_have"]
    overflow = first_phase[MAX_FIRST_PHASE_ITEMS:]
    for item in overflow:
        item["phase"] = "weak"
    first_phase = first_phase[:MAX_FIRST_PHASE_ITEMS]

    phase_items = {
        "must_have": first_phase,
        "weak": [item for item in items if item["phase"] == "weak"],
        "coverage": [item for item in items if item["phase"] == "coverage"],
    }
    phases: list[dict[str, Any]] = []
    for key in ("must_have", "weak", "coverage"):
        phase_entries = phase_items[key]
        if not phase_entries:
            continue
        hours_min = sum(item["hours_min"] for item in phase_entries)
        hours_max = sum(item["hours_max"] for item in phase_entries)
        title, goal = _PHASE_META[key]
        phases.append(
            {
                "key": key,
                "title": title,
                "goal": goal,
                "weeks_min": max(1, math.ceil(hours_min / HOURS_PER_WEEK)),
                "weeks_max": max(1, math.ceil(hours_max / HOURS_PER_WEEK)),
                "items": phase_entries,
            }
        )
    if items:
        phases.append(
            {
                "key": "verify",
                "title": _PHASE_META["verify"][0],
                "goal": _PHASE_META["verify"][1],
                "weeks_min": 1,
                "weeks_max": 1,
                "items": [],
            }
        )

    total_min = sum(item["hours_min"] for item in items)
    total_max = sum(item["hours_max"] for item in items)
    target = _target_level(vacancy.level if vacancy is not None else None, interview.score)
    weak_names = [item["topic_name"] for item in items[:4]]
    summary_parts = [f"Итог интервью: {round(interview.score or 0)}/100."]
    if strengths:
        summary_parts.append("Сильные темы: " + ", ".join(strengths[:4]) + ".")
    if weak_names:
        summary_parts.append("Подтянуть: " + ", ".join(weak_names) + ".")
    summary_parts.append(
        f"План примерно на {total_min}–{total_max} часов и "
        f"{max(1, math.ceil(total_max / HOURS_PER_WEEK))} недель по "
        f"{HOURS_PER_WEEK} часов."
    )

    return {
        "version": SNAPSHOT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "target_level": target,
        "current_score": interview.score,
        "hours_per_week": HOURS_PER_WEEK,
        "summary": " ".join(summary_parts),
        "total_hours_min": total_min,
        "total_hours_max": total_max,
        "phases": phases,
    }


_FOCUS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["topics"],
    "properties": {
        "topics": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["topic_key", "why", "focus", "check"],
                "properties": {
                    "topic_key": {"type": "string"},
                    "why": {"type": "string"},
                    "focus": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 2,
                        "maxItems": 6,
                    },
                    "check": {"type": "string"},
                },
            },
        }
    },
}


async def _generate_focus_explanations(
    provider: LLMProvider,
    snapshot: dict[str, Any],
) -> bool:
    """Дополняет снимок понятными объяснениями через LLM.

    Один структурированный запрос на все темы. При ошибке снимок остаётся
    с шаблонным текстом, отчёт не падает.
    """
    items = [
        item
        for phase in snapshot.get("phases", [])
        for item in phase.get("items", [])
    ][:8]
    if not items:
        return False
    payload = [
        {
            "topic_key": item["topic_key"],
            "topic_name": item["topic_name"],
            "score": item.get("score"),
            "target_level": item.get("target_level"),
            "reason": item.get("reason"),
            "feedback": item.get("feedback", ""),
            "current_focus": item.get("focus", []),
        }
        for item in items
    ]
    messages = [
        ChatMessage(
            role="system",
            content=(
                "Ты методист по подготовке к техническим собеседованиям. "
                "Объясняй темы простым русским языком. Не придумывай ссылки, "
                "названия курсов и факты. Для каждой темы дай: почему она попала "
                "в план, 3–5 конкретных пунктов для изучения и один способ "
                "проверить понимание."
            ),
        ),
        ChatMessage(
            role="user",
            content=(
                "Темы для плана подготовки (JSON):\n"
                + json.dumps(payload, ensure_ascii=False)
                + "\nВерни JSON по схеме."
            ),
        ),
    ]
    try:
        result = await asyncio.wait_for(
            provider.generate_structured(
                messages,
                _FOCUS_SCHEMA,
                schema_name="roadmap_focus",
                temperature=0.2,
                max_tokens=2500,
            ),
            timeout=30,
        )
    except Exception as exc:  # noqa: BLE001 — отчёт не должен падать из-за LLM
        logger.warning("Не удалось сгенерировать пояснения roadmap: %s", exc)
        return False

    data = result.data if isinstance(result.data, dict) else {}
    generated = {
        str(item.get("topic_key")): item
        for item in data.get("topics", [])
        if isinstance(item, dict) and item.get("topic_key")
    }
    changed = False
    for phase in snapshot.get("phases", []):
        for item in phase.get("items", []):
            explanation = generated.get(item["topic_key"])
            if not explanation:
                continue
            why = str(explanation.get("why") or "").strip()
            focus = [
                str(point).strip()
                for point in explanation.get("focus", [])
                if str(point).strip()
            ][:6]
            check = str(explanation.get("check") or "").strip()
            if why:
                item["why"] = why[:1200]
                changed = True
            if focus:
                item["focus"] = focus
                changed = True
            if check:
                item["check"] = check[:800]
                changed = True
    if changed:
        snapshot["focus_generated_at"] = datetime.now(UTC).isoformat()
    return changed


async def roadmap_for_report(
    session: AsyncSession,
    user_id: uuid.UUID,
    interview: InterviewSession,
    *,
    provider: LLMProvider | None = None,
) -> dict[str, Any]:
    """Возвращает снимок roadmap с текущим прогрессом."""
    snapshot = interview.roadmap_snapshot
    if not isinstance(snapshot, dict) or "version" not in snapshot:
        snapshot = await build_roadmap_snapshot(session, interview)
        interview.roadmap_snapshot = snapshot
        interview.roadmap_generated_at = datetime.now(UTC)
        await session.commit()

    if (
        provider is not None
        and not snapshot.get("focus_generated_at")
        and await _generate_focus_explanations(provider, snapshot)
    ):
        interview.roadmap_snapshot = snapshot
        await session.commit()

    states = {
        state.topic_id: state
        for state in (
            await session.scalars(select(UserSkillState).where(UserSkillState.user_id == user_id))
        ).all()
    }
    topic_ids = {
        topic.key: topic.id
        for topic in (
            await session.scalars(
                select(Topic).where(
                    Topic.key.in_(
                        [
                            item["topic_key"]
                            for phase in snapshot.get("phases", [])
                            for item in phase.get("items", [])
                        ]
                    )
                )
            )
        ).all()
    }
    now = datetime.now(UTC)
    phases: list[dict[str, Any]] = []
    done = 0
    remaining_min = 0
    remaining_max = 0
    total = 0
    next_action: str | None = None
    for phase in snapshot.get("phases", []):
        phase_items: list[dict[str, Any]] = []
        for source in phase.get("items", []):
            item = dict(source)
            if not item.get("courses"):
                courses, documentation = _select_courses(
                    item["topic_key"], item["topic_name"], item.get("score")
                )
                item["courses"] = courses
                item["documentation_url"] = item.get("documentation_url") or documentation
            topic_id = topic_ids.get(item["topic_key"])
            state = states.get(topic_id) if topic_id is not None else None
            current = state.verified_level if state is not None else 0
            current = current or 0
            target = int(item.get("target_level", 70))
            stale = bool(
                state is not None
                and state.review_due_at is not None
                and state.review_due_at < now
                and current < target
            )
            if current >= target:
                status = "done"
                done += 1
            elif stale:
                status = "stale"
            elif current > 0:
                status = "in_progress"
            else:
                status = "not_started"
            item["current_level"] = current
            item["status"] = status
            item["remaining_hours_min"] = 0 if status == "done" else item["hours_min"]
            item["remaining_hours_max"] = 0 if status == "done" else item["hours_max"]
            remaining_min += item["remaining_hours_min"]
            remaining_max += item["remaining_hours_max"]
            total += 1
            if status != "done" and next_action is None:
                next_action = (
                    f"{item['topic_name']}: текущий уровень {current}, цель {target}."
                )
            phase_items.append(item)
        if phase_items or phase.get("key") == "verify":
            updated = dict(phase)
            updated["items"] = phase_items
            phases.append(updated)

    if next_action is None:
        next_action = "Все темы roadmap закрыты. Повторите интервью, чтобы подтвердить прогресс."

    return {
        **snapshot,
        "recalculated_at": now.isoformat(),
        "phases": phases,
        "progress_done": done,
        "progress_total": total,
        "remaining_hours_min": remaining_min,
        "remaining_hours_max": remaining_max,
        "remaining_weeks_min": max(1, math.ceil(remaining_min / HOURS_PER_WEEK))
        if total
        else 0,
        "remaining_weeks_max": max(1, math.ceil(remaining_max / HOURS_PER_WEEK))
        if total
        else 0,
        "next_action": next_action,
    }
