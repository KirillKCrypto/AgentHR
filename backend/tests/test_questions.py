"""Банк вопросов: дедупликация, выборка и API."""

from uuid import uuid4

from sqlalchemy import delete, select, update

from app.db.session import async_session_factory
from app.models import Question, Topic
from app.questions.generator import generate_questions
from app.questions.quiz import shuffle_options
from app.services.questions import add_questions, pick_questions, quiz_level
from tests.conftest import ApiUser, SchemaStubProvider


async def _topic(session, key: str = "python") -> Topic:
    """Тема из засеянной онтологии."""
    topic = await session.scalar(select(Topic).where(Topic.key == key))
    assert topic is not None
    return topic


def test_quiz_level_caps_easy_questions() -> None:
    """Высокий балл на простых вопросах не даёт 100 подтверждения."""
    assert quiz_level(1.0, 5) == 100
    assert quiz_level(1.0, 3) == 85
    assert quiz_level(1.0, 2) == 70
    assert quiz_level(0.5, 1) == 50
    assert quiz_level(1.0, 0) == 0


def test_shuffle_options_keeps_correct_answer() -> None:
    """Перемешивание не теряет правильный ответ и меняет позицию."""
    options = ["Правильный", "Неверный 1", "Неверный 2", "Неверный 3"]
    positions = set()
    for _ in range(50):
        shuffled, correct = shuffle_options(options, 0)
        assert shuffled[correct] == "Правильный"
        assert sorted(shuffled) == sorted(options)
        positions.add(correct)

    assert len(positions) > 1


async def test_add_questions_is_idempotent(seeded_db: None) -> None:
    """Повторное добавление того же вопроса не создаёт дубль."""
    marker = uuid4().hex
    async with async_session_factory() as session:
        topic = await _topic(session)
        questions = [
            {"text": f"Что делает Python? {marker}", "expected_points": ["интерпретатор"]}
        ]
        assert await add_questions(session, topic.id, 3, questions) == 1
        assert await add_questions(session, topic.id, 3, questions) == 0
        await session.commit()

    try:
        async with async_session_factory() as session:
            count = len(
                (
                    await session.scalars(
                        select(Question).where(Question.text.like(f"%{marker}%"))
                    )
                ).all()
            )
        assert count == 1
    finally:
        async with async_session_factory() as session:
            await session.execute(delete(Question).where(Question.text.like(f"%{marker}%")))
            await session.commit()


async def test_pick_questions_filters_and_excludes(seeded_db: None) -> None:
    """Выборка уважает сложность и исключает уже показанные вопросы."""
    marker = uuid4().hex
    async with async_session_factory() as session:
        topic = await _topic(session)
        questions = [
            {"text": f"Вопрос {index} {marker}", "expected_points": []} for index in range(3)
        ]
        assert await add_questions(session, topic.id, 3, questions) == 3
        await session.commit()

        picked = await pick_questions(session, topic.id, difficulty=3, limit=10)
        assert len(picked) >= 3
        assert all(item.difficulty == 3 for item in picked)

        excluded = {picked[0].id}
        without = await pick_questions(
            session, topic.id, difficulty=3, limit=10, exclude_ids=excluded
        )
        assert excluded.isdisjoint({item.id for item in without})

    async with async_session_factory() as session:
        await session.execute(delete(Question).where(Question.text.like(f"%{marker}%")))
        await session.commit()


async def test_generate_questions_parses_provider_response(seeded_db: None) -> None:
    """Генератор разбирает структурированный ответ LLM."""
    provider = SchemaStubProvider(
        {
            "interview_questions": {
                "questions": [
                    {"text": "Чем отличается list от tuple?", "expected_points": ["изменяемость"]}
                ]
            }
        }
    )
    async with async_session_factory() as session:
        topic = await _topic(session)

    items = await generate_questions(provider, topic, 3, 1)

    assert len(items) == 1
    assert "tuple" in items[0]["text"]


async def test_questions_api_returns_random_items(api_user: ApiUser) -> None:
    """GET /questions отдаёт вопросы по теме."""
    marker = uuid4().hex
    async with async_session_factory() as session:
        topic = await _topic(session)
        questions = [
            {"text": f"API вопрос {index} {marker}", "expected_points": ["пункт"]}
            for index in range(2)
        ]
        await add_questions(session, topic.id, 3, questions)
        await session.commit()

    try:
        response = await api_user.client.get(
            "/questions",
            params={"topic_key": "python", "difficulty": 3, "limit": 2},
            headers=api_user.headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert len(body) == 2
        assert all(isinstance(item["expected_points"], list) for item in body)
    finally:
        async with async_session_factory() as session:
            await session.execute(delete(Question).where(Question.text.like(f"%{marker}%")))
            await session.commit()


async def test_questions_test_api_returns_mixed_difficulty(api_user: ApiUser) -> None:
    """Тест по теме содержит вопросы разной сложности."""
    response = await api_user.client.get(
        "/questions/test",
        params={"topic_key": "python", "count": 10},
        headers=api_user.headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert 5 <= len(body) <= 10
    assert len({item["difficulty"] for item in body}) >= 2


async def test_quiz_api_returns_options_and_grades(api_user: ApiUser) -> None:
    """Тест отдаёт варианты ответа, а проверка считает метрику и разбор."""
    api_user.provider.responses["quiz_options"] = {
        "items": [
            {
                "number": number,
                "options": ["Вариант A", "Вариант B", "Вариант C", "Вариант D"],
                "correct_index": 0,
                "explanation": (
                    "Почему верно: ответ A описывает корректный принцип. "
                    "Почему остальные неверны: B, C и D содержат неверные допущения. "
                    "Принцип: проверяется понимание причинно-следственной связи."
                ),
            }
            for number in range(1, 11)
        ]
    }

    started = await api_user.client.post(
        "/questions/quiz",
        json={"topic_key": "python", "count": 10},
        headers=api_user.headers,
    )
    assert started.status_code == 201, started.text
    quiz = started.json()
    assert quiz["attempt"] == 1
    assert quiz["max_attempts"] == 2
    assert 5 <= len(quiz["questions"]) <= 10
    assert all(len(question["options"]) == 4 for question in quiz["questions"])
    assert all("correct_option" not in question for question in quiz["questions"])

    answers = [
        {"question_id": question["id"], "selected_option": 0}
        for question in quiz["questions"]
    ]
    graded = await api_user.client.post(
        "/questions/quiz/grade",
        json={"topic_key": "python", "answers": answers},
        headers=api_user.headers,
    )
    assert graded.status_code == 200, graded.text
    result = graded.json()
    assert result["total"] == len(quiz["questions"])
    assert result["correct_count"] == sum(item["is_correct"] for item in result["items"])
    assert 0 <= result["score"] <= 1
    max_correct = max(
        (item["difficulty"] for item in result["items"] if item["is_correct"]),
        default=0,
    )
    assert result["level"] == quiz_level(result["score"], max_correct)
    assert result["level"] <= round(result["score"] * 100)
    assert all(item["correct_option"] in range(4) for item in result["items"])

    retry = await api_user.client.post(
        "/questions/quiz",
        json={"topic_key": "python", "count": 10},
        headers=api_user.headers,
    )
    assert retry.status_code == 201, retry.text
    retry_quiz = retry.json()
    assert retry_quiz["attempt"] == 2
    wrong_answers = [
        {"question_id": question["id"], "selected_option": 1}
        for question in retry_quiz["questions"]
    ]
    retry_graded = await api_user.client.post(
        "/questions/quiz/grade",
        json={"topic_key": "python", "answers": wrong_answers},
        headers=api_user.headers,
    )
    assert retry_graded.status_code == 200, retry_graded.text
    retry_result = retry_graded.json()
    best_level = max(result["level"], retry_result["level"])

    exhausted = await api_user.client.post(
        "/questions/quiz",
        json={"topic_key": "python", "count": 10},
        headers=api_user.headers,
    )
    assert exhausted.status_code == 409

    saved = await api_user.client.get(
        "/questions/quiz/python/result",
        headers=api_user.headers,
    )
    assert saved.status_code == 200
    assert saved.json()["level"] == best_level
    assert saved.json()["attempts_count"] == 2
    assert saved.json()["can_retry"] is False

    profile = await api_user.client.get("/profile", headers=api_user.headers)
    python = next(
        topic for topic in profile.json()["topics"] if topic["topic_key"] == "python"
    )
    assert python["source"] == "test"
    assert python["verified_level"] == best_level
    assert python["evidence_type"] == "test"
    assert python["review_due_at"] is not None
    assert python["review_interval_days"] >= 1
    assert python["proficiency"] == best_level

    async with async_session_factory() as session:
        await session.execute(
            update(Question)
            .where(Question.id.in_([question["id"] for question in quiz["questions"]]))
            .values(options=[], correct_option=None, explanation=None)
        )
        await session.commit()


async def test_quiz_generates_missing_questions(api_user: ApiUser) -> None:
    """Тест по теме без банка лениво генерирует вопросы, а не падает."""
    api_user.provider.responses["vacancy_requirements"] = {
        "title": "Backend",
        "company": "Acme",
        "level": "middle",
        "skills": [
            {
                "name": "CustomFramework",
                "required_level": 70,
                "weight": 1.0,
                "evidence": "CustomFramework",
                "confidence": 0.9,
            }
        ],
    }
    vacancy = await api_user.client.post(
        "/vacancies",
        json={"title": "Backend", "raw_text": "CustomFramework"},
        headers=api_user.headers,
    )
    assert vacancy.status_code == 201, vacancy.text
    topic_key = vacancy.json()["skills"][0]["topic"]["key"]

    api_user.provider.responses["interview_questions"] = {
        "questions": [
            {
                "slot": number,
                "text": (
                    f"Какой этап {number} жизненного цикла CustomFramework "
                    "нужно проверить первым?"
                ),
                "competency": "жизненный цикл",
                "principle_key": f"lifecycle_stage_{number}",
                "expected_points": ["инициализация", "обновление", "завершение"],
            }
            for number in range(1, 11)
        ]
    }
    api_user.provider.responses["quiz_options"] = {
        "items": [
            {
                "number": number,
                "options": ["Вариант A", "Вариант B", "Вариант C", "Вариант D"],
                "correct_index": 0,
                "explanation": (
                    "Почему верно: ответ A описывает корректный принцип. "
                    "Почему остальные неверны: B, C и D содержат неверные допущения. "
                    "Принцип: проверяется понимание причинно-следственной связи."
                ),
            }
            for number in range(1, 11)
        ]
    }

    started = await api_user.client.post(
        "/questions/quiz",
        json={"topic_key": topic_key, "count": 10},
        headers=api_user.headers,
    )
    assert started.status_code == 201, started.text
    assert 5 <= len(started.json()["questions"]) <= 10
