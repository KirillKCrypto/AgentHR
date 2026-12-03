"""Pydantic-схемы интервью."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class InterviewCreate(BaseModel):
    """Запрос на создание интервью по конкретной вакансии."""

    vacancy_id: UUID


class InterviewTurnRead(BaseModel):
    """Вопрос интервью и результат ответа."""

    id: UUID
    position: int
    topic_id: UUID
    topic_key: str
    topic_name: str
    question_text: str
    context: str | None = None
    kind: str = "base"
    parent_turn_id: UUID | None = None
    deadline_at: datetime | None = None
    answer_mode: str = "text"
    difficulty: int
    status: str
    answer_text: str | None = None
    score: float | None = None
    verdict: str | None = None
    feedback: str | None = None
    covered_points: list[str] = []
    missed_points: list[str] = []
    score_breakdown: dict[str, Any] | None = None
    answered_at: datetime | None = None


class InterviewRead(BaseModel):
    """Сессия интервью."""

    id: UUID
    user_id: UUID
    plan_id: UUID | None = None
    vacancy_id: UUID | None = None
    vacancy_title: str | None = None
    title: str
    status: str
    score: float | None = None
    level: int | None = None
    question_count: int
    max_questions: int = 8
    answer_seconds: int = 300
    answered_count: int
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    server_time: datetime | None = None
    reused: bool = False
    turns: list[InterviewTurnRead] = []


class InterviewSummaryRead(BaseModel):
    """Краткая карточка интервью."""

    id: UUID
    title: str
    status: str
    level: int | None = None
    vacancy_id: UUID | None = None
    vacancy_title: str | None = None
    score: float | None = None
    question_count: int
    max_questions: int = 8
    answered_count: int
    created_at: datetime
    finished_at: datetime | None = None


class InterviewReportTopicRead(BaseModel):
    """Тема в итоговом отчёте интервью."""

    topic_key: str
    topic_name: str
    score: float | None = None
    missed_points: list[str] = []


class RoadmapCourseRead(BaseModel):
    """Курс или документация в roadmap."""

    title: str
    provider: str
    url: str
    language: str
    free: bool
    hours: float
    level: str
    format: str
    verified: bool = True


class RoadmapItemRead(BaseModel):
    """Тема roadmap с текущим прогрессом."""

    topic_key: str
    topic_name: str
    score: float | None = None
    target_level: int
    current_level: int = 0
    status: str
    reason: str
    focus: list[str] = []
    why: str | None = None
    check: str | None = None
    courses: list[RoadmapCourseRead] = []
    documentation_url: str | None = None
    hours_min: int
    hours_max: int
    remaining_hours_min: int = 0
    remaining_hours_max: int = 0
    success_criteria: str


class RoadmapPhaseRead(BaseModel):
    """Фаза roadmap."""

    key: str
    title: str
    goal: str
    weeks_min: int
    weeks_max: int
    items: list[RoadmapItemRead] = []


class RoadmapRead(BaseModel):
    """Roadmap подготовки после интервью."""

    generated_at: datetime | None = None
    recalculated_at: datetime | None = None
    target_level: str
    current_score: float | None = None
    hours_per_week: int
    summary: str
    total_hours_min: int
    total_hours_max: int
    remaining_hours_min: int = 0
    remaining_hours_max: int = 0
    remaining_weeks_min: int = 0
    remaining_weeks_max: int = 0
    progress_done: int = 0
    progress_total: int = 0
    next_action: str
    phases: list[RoadmapPhaseRead] = []


class InterviewReportRead(BaseModel):
    """Итоги завершённого интервью."""

    interview_id: UUID
    status: str
    score: float | None = None
    level: int | None = None
    vacancy_id: UUID | None = None
    vacancy_title: str | None = None
    finished_at: datetime | None = None
    question_count: int = 0
    answered_count: int = 0
    dimensions: dict[str, float] = {}
    previous_score: float | None = None
    delta: float | None = None
    strengths: list[InterviewReportTopicRead] = []
    improvements: list[InterviewReportTopicRead] = []
    untouched: list[InterviewReportTopicRead] = []
    roadmap: RoadmapRead | None = None


class InterviewAnswerRequest(BaseModel):
    """Ответ на текущий вопрос."""

    turn_id: UUID
    answer_text: str = Field(min_length=0, max_length=5000)
    answer_mode: Literal["text", "voice"] = "text"
    timed_out: bool = False


class InterviewAnswerRead(BaseModel):
    """Результат ответа."""

    turn: InterviewTurnRead
    next_turn: InterviewTurnRead | None = None
    session: InterviewRead
    finished: bool


class TranscriptionRead(BaseModel):
    """Распознанный текст голосового ответа."""

    text: str
    duration_ms: int | None = None
    confidence: float | None = None
