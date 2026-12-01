"""Интеграционные тесты API анализа: вакансии, резюме, профиль и разрывы."""

import pytest

from tests.conftest import RESUME_TEXT, VACANCY_TEXT, ApiUser


async def _create_vacancy(user: ApiUser) -> dict:
    """Создаёт вакансию через API."""
    response = await user.client.post(
        "/vacancies",
        json={"title": "Python-разработчик", "company": "Acme", "raw_text": VACANCY_TEXT},
        headers=user.headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_resume(user: ApiUser) -> dict:
    """Создаёт резюме через API."""
    response = await user.client.post(
        "/resumes",
        json={"title": "Резюме", "raw_text": RESUME_TEXT},
        headers=user.headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_vacancy_extracts_and_matches_skills(api_user: ApiUser) -> None:
    """Вакансия сохраняется с извлечёнными навыками и темами онтологии."""
    body = await _create_vacancy(api_user)

    assert body["title"] == "Python-разработчик"
    assert body["company"] == "Acme"
    assert body["user_id"] == api_user.user_id

    skills = {skill["raw_name"]: skill for skill in body["skills"]}
    assert set(skills) == {"Python", "PostgreSQL", "Kafka"}
    assert skills["Python"]["topic"]["key"] == "python"
    assert skills["Python"]["match_method"] == "exact"
    assert skills["Python"]["level"] == 70
    assert skills["PostgreSQL"]["topic"]["key"] == "postgresql"
    assert skills["PostgreSQL"]["match_method"] == "exact"
    # В онтологии v2 Kafka — отдельный навык, а не «вне словаря»
    assert skills["Kafka"]["topic"]["key"] == "kafka"
    assert skills["Kafka"]["match_method"] == "exact"


async def test_resume_updates_profile(api_user: ApiUser) -> None:
    """Резюме создаёт срез профиля знаний и сохраняет навыки вне онтологии."""
    resume = await _create_resume(api_user)
    assert {skill["raw_name"] for skill in resume["skills"]} == {"Python", "SQL", "Docker"}

    response = await api_user.client.get("/profile", headers=api_user.headers)

    assert response.status_code == 200
    profile = response.json()
    topics = {topic["topic_key"]: topic for topic in profile["topics"]}
    assert topics["python"]["proficiency"] == 75
    assert topics["python"]["source"] == "resume"
    assert topics["sql"]["proficiency"] == 50
    assert topics["docker"]["proficiency"] == 40
    assert profile["unmatched_skills"] == []


async def test_analysis_returns_gaps_and_readiness(api_user: ApiUser) -> None:
    """Совместный анализ считает разрывы и готовность к вакансии."""
    vacancy = await _create_vacancy(api_user)
    resume = await _create_resume(api_user)

    response = await api_user.client.post(
        "/analysis",
        json={"vacancy_id": vacancy["id"], "resume_id": resume["id"]},
        headers=api_user.headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["vacancy"]["id"] == vacancy["id"]
    assert body["resume"]["id"] == resume["id"]

    gaps = {item["skill_name"]: item for item in body["gaps"]["items"]}
    assert gaps["Python"]["satisfied"] is True
    assert gaps["Python"]["user_level"] == 75
    # PostgreSQL — отдельный навык: знаний SQL недостаточно для зачёта.
    assert gaps["PostgreSQL"]["gap"] == 60
    assert gaps["PostgreSQL"]["satisfied"] is False
    assert gaps["Kafka"]["topic_key"] == "kafka"
    assert body["gaps"]["unmatched_count"] == 0
    # (1.0 * 75/70 + 0.8 * 0/60 + 0.3 * 0/40) / 2.1
    assert body["gaps"]["overall_readiness"] == pytest.approx(0.476, abs=0.001)
    assert body["gaps"]["coverage_all"] == pytest.approx(0.476, abs=0.001)
    assert body["gaps"]["confirmed_readiness"] == pytest.approx(0.476, abs=0.001)
    assert body["gaps"]["critical_readiness"] == pytest.approx(0.476, abs=0.001)
    assert body["gaps"]["satisfied_count"] == 1
    assert body["gaps"]["requirements_count"] == 3
    assert body["gaps"]["average_gap"] == pytest.approx(28.6, abs=0.1)
    recommendations = body["gaps"]["recommendations"]
    assert [item["skill_name"] for item in recommendations] == ["PostgreSQL", "Kafka"]
    assert recommendations[0]["priority"] == pytest.approx(0.8, abs=0.001)
    assert recommendations[0]["criticality"] == "must_have"
    assert body["gaps"]["provisional_count"] == 0
    assert body["gaps"]["provisional_weight"] == 0
    assert body["gaps"]["confirmed_weight"] == pytest.approx(2.1, abs=0.001)


async def test_or_and_requirement_groups_affect_readiness(api_user: ApiUser) -> None:
    """OR берёт лучший вариант, AND требует все элементы группы."""
    api_user.provider.responses["vacancy_requirements"] = {
        "title": "Grouped vacancy",
        "company": "Acme",
        "level": "middle",
        "skills": [
            {
                "name": "Python",
                "required_level": 70,
                "weight": 1.0,
                "evidence": "Python or Java",
                "confidence": 0.9,
                "group": "g1",
                "logic": "OR",
            },
            {
                "name": "Java",
                "required_level": 70,
                "weight": 1.0,
                "evidence": "Python or Java",
                "confidence": 0.9,
                "group": "g1",
                "logic": "OR",
                "criticality": "nice_to_have",
            },
            {
                "name": "Docker",
                "required_level": 70,
                "weight": 1.0,
                "evidence": "Docker and Kubernetes",
                "confidence": 0.9,
                "group": "g2",
                "logic": "AND",
            },
            {
                "name": "Kubernetes",
                "required_level": 70,
                "weight": 1.0,
                "evidence": "Docker and Kubernetes",
                "confidence": 0.9,
                "group": "g2",
                "logic": "AND",
            },
            {
                "name": "SQL",
                "required_level": 70,
                "weight": 1.0,
                "evidence": "SQL",
                "confidence": 0.9,
                "criticality": "nice_to_have",
            },
        ],
    }
    api_user.provider.responses["resume_skills"] = {
        "experience_years": 2.0,
        "self_level": "middle",
        "skills": [
            {
                "name": "Python",
                "proficiency": 80,
                "evidence": "Python",
                "confidence": 0.9,
            },
            {
                "name": "Docker",
                "proficiency": 70,
                "evidence": "Docker",
                "confidence": 0.9,
            },
            {
                "name": "SQL",
                "proficiency": 80,
                "evidence": "SQL",
                "confidence": 0.9,
            },
        ],
    }
    vacancy_response = await api_user.client.post(
        "/vacancies",
        json={"title": "Grouped vacancy", "raw_text": "Python or Java; Docker and Kubernetes; SQL"},
        headers=api_user.headers,
    )
    assert vacancy_response.status_code == 201, vacancy_response.text
    resume_response = await api_user.client.post(
        "/resumes",
        json={"title": "Резюме", "raw_text": "Python, Docker, SQL"},
        headers=api_user.headers,
    )
    assert resume_response.status_code == 201, resume_response.text

    analysis = await api_user.client.post(
        "/analysis",
        json={
            "vacancy_id": vacancy_response.json()["id"],
            "resume_id": resume_response.json()["id"],
        },
        headers=api_user.headers,
    )
    assert analysis.status_code == 200, analysis.text
    gaps = analysis.json()["gaps"]
    items = {item["skill_name"]: item for item in gaps["items"]}

    # OR: Python закрывает группу; AND: Kubernetes не закрыт; SQL закрыт.
    # (1.0 + 0.0 + 1.0) / (1.0 + 2.0 + 1.0) = 0.5
    assert gaps["coverage_all"] == pytest.approx(0.5, abs=0.001)
    assert gaps["confirmed_readiness"] == pytest.approx(0.5, abs=0.001)
    assert gaps["confirmed_weight"] == pytest.approx(4.0, abs=0.001)
    assert gaps["critical_count"] == 3
    assert gaps["critical_weight"] == pytest.approx(3.0, abs=0.001)
    assert gaps["critical_gap_count"] == 1
    assert items["Java"]["requirement_group"] == "g1"
    assert items["Java"]["requirement_logic"] == "OR"
    assert items["Java"]["criticality"] == "nice_to_have"
    assert items["Kubernetes"]["requirement_group"] == "g2"
    assert items["Kubernetes"]["requirement_logic"] == "AND"
    assert items["Kubernetes"]["criticality"] == "must_have"


async def test_documents_are_isolated_by_user(api_user: ApiUser, second_user: ApiUser) -> None:
    """Чужой пользователь не видит документы и анализ."""
    vacancy = await _create_vacancy(api_user)
    resume = await _create_resume(api_user)

    response = await second_user.client.get(
        f"/vacancies/{vacancy['id']}", headers=second_user.headers
    )
    assert response.status_code == 404

    response = await second_user.client.post(
        "/analysis",
        json={"vacancy_id": vacancy["id"], "resume_id": resume["id"]},
        headers=second_user.headers,
    )
    assert response.status_code == 404

    profile = await second_user.client.get("/profile", headers=second_user.headers)
    assert profile.status_code == 200
    assert profile.json()["topics"] == []


async def test_vacancy_and_resume_lists(api_user: ApiUser) -> None:
    """Списки документов отдают сводку без навыков."""
    vacancy = await _create_vacancy(api_user)
    resume = await _create_resume(api_user)

    vacancies = await api_user.client.get("/vacancies", headers=api_user.headers)
    resumes = await api_user.client.get("/resumes", headers=api_user.headers)

    assert vacancies.status_code == 200
    assert [item["id"] for item in vacancies.json()] == [vacancy["id"]]
    assert "raw_text" not in vacancies.json()[0]

    assert resumes.status_code == 200
    assert [item["id"] for item in resumes.json()] == [resume["id"]]


async def test_endpoints_require_authentication(api_user: ApiUser) -> None:
    """Без токена доменные эндпоинты недоступны."""
    response = await api_user.client.post("/vacancies", json={"raw_text": VACANCY_TEXT})
    assert response.status_code == 401

    profile = await api_user.client.get("/profile")
    assert profile.status_code == 401


async def test_empty_vacancy_text_is_rejected(api_user: ApiUser) -> None:
    """Пустой текст вакансии не доходит до модели."""
    response = await api_user.client.post(
        "/vacancies", json={"raw_text": ""}, headers=api_user.headers
    )

    assert response.status_code == 422
    assert api_user.provider.calls == []


async def test_llm_failure_returns_502(api_user: ApiUser) -> None:
    """Недоступность модели — понятная ошибка шлюза, а не 500."""
    api_user.provider.responses.clear()

    response = await api_user.client.post(
        "/vacancies", json={"raw_text": VACANCY_TEXT}, headers=api_user.headers
    )

    assert response.status_code == 502


async def test_critical_readiness_needs_fully_closed_requirements(
    api_user: ApiUser,
) -> None:
    """Разрыв в один пункт не даёт 100% по обязательным требованиям."""
    api_user.provider.responses["vacancy_requirements"] = {
        "title": "Backend",
        "company": "Acme",
        "level": "middle",
        "skills": [
            {
                "name": "Python",
                "required_level": 80,
                "weight": 1.0,
                "evidence": "Python",
                "confidence": 0.9,
                "criticality": "must_have",
            }
        ],
    }
    api_user.provider.responses["resume_skills"] = {
        "experience_years": 3.0,
        "self_level": "middle",
        "skills": [
            {
                "name": "Python",
                "proficiency": 79,
                "evidence": "Python",
                "confidence": 0.9,
            }
        ],
    }
    vacancy = await api_user.client.post(
        "/vacancies",
        json={"title": "Backend", "raw_text": "Python"},
        headers=api_user.headers,
    )
    assert vacancy.status_code == 201, vacancy.text
    resume = await api_user.client.post(
        "/resumes",
        json={"title": "Резюме", "raw_text": "Python"},
        headers=api_user.headers,
    )
    assert resume.status_code == 201, resume.text

    gaps = await api_user.client.get(
        f"/profile/gaps?vacancy_id={vacancy.json()['id']}",
        headers=api_user.headers,
    )
    assert gaps.status_code == 200, gaps.text
    body = gaps.json()

    assert body["critical_readiness"] == 0.0
    assert body["critical_gap_count"] == 1
    assert body["satisfied_count"] == 0
    assert body["coverage_all"] == pytest.approx(0.988, abs=0.001)
    assert body["readiness"] < body["coverage_all"]
    assert body["readiness_low"] <= body["readiness"] <= body["readiness_high"]


async def test_or_alternative_closes_critical_requirement(api_user: ApiUser) -> None:
    """OR-альтернатива закрывает обязательное требование и не считается разрывом."""
    api_user.provider.responses["vacancy_requirements"] = {
        "title": "Backend",
        "company": "Acme",
        "level": "middle",
        "skills": [
            {
                "name": "Python",
                "required_level": 70,
                "weight": 1.0,
                "evidence": "Python or Java",
                "confidence": 0.9,
                "group": "g1",
                "logic": "OR",
            },
            {
                "name": "Java",
                "required_level": 70,
                "weight": 1.0,
                "evidence": "Python or Java",
                "confidence": 0.9,
                "group": "g1",
                "logic": "OR",
            },
        ],
    }
    api_user.provider.responses["resume_skills"] = {
        "experience_years": 3.0,
        "self_level": "middle",
        "skills": [
            {
                "name": "Python",
                "proficiency": 80,
                "evidence": "Python",
                "confidence": 0.9,
            }
        ],
    }
    vacancy = await api_user.client.post(
        "/vacancies",
        json={"title": "Backend", "raw_text": "Python or Java"},
        headers=api_user.headers,
    )
    assert vacancy.status_code == 201, vacancy.text
    resume = await api_user.client.post(
        "/resumes",
        json={"title": "Резюме", "raw_text": "Python"},
        headers=api_user.headers,
    )
    assert resume.status_code == 201, resume.text

    gaps = await api_user.client.get(
        f"/profile/gaps?vacancy_id={vacancy.json()['id']}",
        headers=api_user.headers,
    )
    assert gaps.status_code == 200, gaps.text
    body = gaps.json()
    items = {item["skill_name"]: item for item in body["items"]}

    assert body["critical_readiness"] == 1.0
    assert body["critical_gap_count"] == 0
    assert body["satisfied_count"] == 1
    assert body["requirements_count"] == 1
    assert items["Java"]["covered_by_alternative"] is True
    assert items["Python"]["satisfied"] is True


async def test_gaps_can_use_selected_resume(api_user: ApiUser) -> None:
    """Готовность под вакансию считается по выбранному резюме."""
    vacancy = await _create_vacancy(api_user)

    api_user.provider.responses["resume_skills"] = {
        "experience_years": 5.0,
        "self_level": "senior",
        "skills": [
            {
                "name": "Python",
                "proficiency": 90,
                "evidence": "5 лет на Python",
                "confidence": 0.9,
            },
            {"name": "SQL", "proficiency": 80, "evidence": "SQL", "confidence": 0.8},
            {"name": "Docker", "proficiency": 70, "evidence": "Docker", "confidence": 0.8},
        ],
    }
    strong = await _create_resume(api_user)

    api_user.provider.responses["resume_skills"] = {
        "experience_years": 1.0,
        "self_level": "junior",
        "skills": [
            {"name": "Python", "proficiency": 20, "evidence": "учился", "confidence": 0.5},
            {"name": "SQL", "proficiency": 10, "evidence": "учился", "confidence": 0.5},
            {"name": "Docker", "proficiency": 10, "evidence": "учился", "confidence": 0.5},
        ],
    }
    weak_response = await api_user.client.post(
        "/resumes",
        json={
            "title": "Слабое резюме",
            "raw_text": "Junior. Только начал изучать Python и SQL.",
        },
        headers=api_user.headers,
    )
    assert weak_response.status_code == 201, weak_response.text
    weak = weak_response.json()

    strong_response = await api_user.client.get(
        f"/profile/gaps?vacancy_id={vacancy['id']}&resume_id={strong['id']}",
        headers=api_user.headers,
    )
    weak_response = await api_user.client.get(
        f"/profile/gaps?vacancy_id={vacancy['id']}&resume_id={weak['id']}",
        headers=api_user.headers,
    )
    active_response = await api_user.client.get(
        f"/profile/gaps?vacancy_id={vacancy['id']}",
        headers=api_user.headers,
    )

    assert strong_response.status_code == 200, strong_response.text
    assert weak_response.status_code == 200, weak_response.text
    assert active_response.status_code == 200, active_response.text

    strong_gaps = {item["skill_name"]: item for item in strong_response.json()["items"]}
    weak_gaps = {item["skill_name"]: item for item in weak_response.json()["items"]}
    assert strong_gaps["Python"]["user_level"] == 90
    assert weak_gaps["Python"]["user_level"] == 20
    assert strong_response.json()["resume_id"] == strong["id"]
    assert weak_response.json()["resume_id"] == weak["id"]
    assert active_response.json()["resume_id"] == weak["id"]
    assert strong_response.json()["potential_readiness"] > weak_response.json()["potential_readiness"]
    assert strong_response.json()["self_readiness"] > weak_response.json()["self_readiness"]


async def test_gaps_rejects_foreign_resume(api_user: ApiUser) -> None:
    """Нельзя оценить чужое резюме под свою вакансию."""
    vacancy = await _create_vacancy(api_user)
    response = await api_user.client.get(
        f"/profile/gaps?vacancy_id={vacancy['id']}&resume_id=00000000-0000-0000-0000-000000000001",
        headers=api_user.headers,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Резюме не найдено"
