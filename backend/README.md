# Backend

Backend-приложение AgentHR на FastAPI. Реализованы: каркас, health-эндпоинты,
JWT-аутентификация, слой LLM (mock/DeepSeek), подключение к БД, Agent Harness на Deep Agents,
модели User/AgentAction/граф знаний и онтология v3 с идемпотентным сидом, доменные REST API
(вакансии, резюме, профиль знаний, gap-анализ) и агентские tools поверх сервисного слоя.

Стек: Python 3.13, FastAPI, SQLAlchemy 2 (async) + asyncpg, Alembic, PyJWT, pwdlib (argon2),
openai, Deep Agents (LangGraph + LangChain core). Образ контейнера — `python:3.13-slim` + uv.

## Запуск

```powershell
uv sync
Copy-Item .env.example .env              # один раз, локальные настройки не коммитятся
uv run alembic upgrade head              # применить миграции (нужна запущенная БД из infra/)
uv run python -m app.ontology.seed       # засеять онтологию (идемпотентно, нужна БД)
uv run uvicorn app.main:app --reload     # http://127.0.0.1:8000, документация — /docs
```

## Запуск в контейнере

```powershell
cd ../infra
docker compose up -d --build    # agenthr-api на http://127.0.0.1:8000
```

- Образ — `backend/Dockerfile`: `python:3.13-slim` + uv, зависимости из `uv.lock`
  (`uv sync --frozen --no-dev`).
- `docker/entrypoint.sh` при старте применяет миграции (`alembic upgrade head`), синхронизирует
  онтологию пакета (`python -m app.ontology.seed`) и запускает uvicorn на `0.0.0.0:8000`.
- Настройки контейнера — в `infra/.env`; `DATABASE_URL` внутри compose-сети указывает на
  `postgres:5432` (задаётся в `infra/docker-compose.yml`).
- Тесты и ruff в образ не входят (dev-зависимости) — запускайте их локально через `uv run`.

## Эндпоинты

- `GET /health`, `GET /health/db` — проверки работоспособности;
- `POST /auth/register` — регистрация `{email, password}` → 201 (409, если email занят);
- `POST /auth/login` — вход `{email, password}` → `{access_token, refresh_token, token_type}`;
- `POST /auth/refresh` — обновление пары токенов `{refresh_token}`;
- `GET /me` — текущий пользователь (заголовок `Authorization: Bearer <access_token>`);
- `POST /vacancies` — загрузка текста вакансии `{title?, company?, raw_text}`: извлечение
  требований LLM, включая уровень позиции, нормализация к онтологии, запись навыков; 201
  (422 — пустой/нечитаемый документ, 502 — LLM недоступна);
- `GET /vacancies`, `GET /vacancies/{id}` — список и карточка вакансии с навыками;
- `POST /resumes` — загрузка текста резюме: извлечение навыков, запись и пересборка профиля;
- `POST /resumes/upload` — загрузка файла PDF/DOCX (`multipart/form-data`, поле `file`,
  опционально `title`): извлечение текста, навыков и пересборка профиля; файл не сохраняется;
- `GET /resumes`, `GET /resumes/{id}` — список и карточка резюме;
- `GET /profile` — профиль знаний: уровень по темам онтологии + навыки вне онтологии;
- `GET /profile/gaps?vacancy_id=...&resume_id=...` — разрывы, `coverage_all`,
  `critical_readiness`, `readiness` с критическим гейтом, `readiness_low/high`,
  `self_readiness` по выбранному резюме, `verified_readiness` по тестам и
  интервью; `resume_id` опционален: без него берётся активное резюме, с ним
  готовность считается по выбранному резюме; у темы профиля есть `evidence_type`
  и `verified_level`;
- `POST /plans` — план из слабых и незатронутых тем: разрывы вакансии, слабые ответы
  и непройденные темы последнего интервью, низкий уровень профиля (`vacancy_id` опционален);
  повторный запрос при том же источнике и неизменном профиле возвращает план с `reused=true`;
- `GET /plans`, `GET /plans/{id}` — список и карточка плана;
- `GET /questions?topic_key=...&difficulty=...&limit=...` — случайные вопросы банка;
- `GET /dashboard?vacancy_id=...` — сводный прогресс: готовность, фокус, последнее интервью,
  история, план и активность;
- `GET /plans/{id}/progress` — живой прогресс плана по темам;
- `POST /questions/quiz` — тест из 10 вопросов; если в банке темы не хватает вопросов,
  они генерируются лениво перед стартом, затем готовятся варианты ответа;
- `POST /questions/quiz/grade` — проверка ответов, сохранение результата и обновление профиля;
- `GET /questions/quiz/{topic_key}/result` — сохранённый результат теста (404, если теста не было).
  Тест по теме проходится один раз, повторный старт возвращает 409.
- `POST /interviews` — интервью только по конкретной вакансии `{vacancy_id}`; если активная
  сессия уже есть, она возвращается с HTTP 200 и сохранёнными ответами; у вопроса есть
  дедлайн (по умолчанию 5 минут), `answer_mode` — текст или голос; после дедлайна ответ
  отклоняется, таймаут фиксируется;
- `GET /interviews`, `GET /interviews/{id}` — история и карточка интервью;
- `GET /interviews/{id}/report` — итоги завершённого интервью: сильные темы, что подтянуть,
  незатронутые темы вакансии и `roadmap`: снимок плана на момент интервью, фазы, курсы,
  часы и живой прогресс по текущим подтверждённым уровням;
- `POST /interviews/{id}/answers` — ответ и LLM-оценка;
- `POST /interviews/{id}/answers/stream` - то же, фидбек отдаётся SSE-потоком;
- `POST /transcriptions` — голосовой ввод: multipart `file`, `interview_id`, `turn_id`;
  прокси в STT-сервис GigaAM, аудио не сохраняется; без `STT_BASE_URL` — 503;
- `POST /analysis` — совместный анализ загруженных документов `{vacancy_id, resume_id}`:
  документы, профиль и разрывы одним ответом (без вызовов LLM — только чтение и расчёт).

Доменные эндпоинты требуют access-токен и изолированы по владельцу: чужой документ
возвращает 404, а не 403 — существование чужих записей не раскрывается.

## LLM

- По умолчанию `LLM_PROVIDER=mock` — детерминированный провайдер для тестов, сеть не нужна.
- Основной провайдер — DeepSeek: `LLM_PROVIDER=openai`, `OPENAI_BASE_URL=https://api.deepseek.com`,
  `OPENAI_MODEL=deepseek-flash`, `OPENAI_API_KEY` в `backend/.env`. Слой OpenAI-совместимый,
  поэтому официальный OpenAI подключается сменой базового URL и модели.
- Интерфейс (`app/llm/base.py`): `generate_with_tools` (function calling),
  `generate_structured` (структурированный JSON по схеме) и `generate_stream`
  (текстовый поток для SSE-фидбека интервью).
- Стриминг интервью: оценка ответа — structured JSON, затем отдельный
  `generate_stream` отдаёт текст фидбека токенами через SSE. Оценка и разбор
  сохраняются до начала потока, поэтому обрыв связи не теряет результат.
- Структурированный вывод задаётся `LLM_STRUCTURED_MODE`:
  `json_schema` — штатный `response_format=json_schema` с откатом в промпт (OpenAI);
  `json_object` — схема в промпте + `response_format=json_object` (DeepSeek, по умолчанию
  для него); `prompt` — только схема в промпте, без `response_format`.
  Ответ очищается от markdown-обёртки и разбирается как JSON-объект.
- Таймауты и повторы: `OPENAI_TIMEOUT_SECONDS` (по умолчанию 60) и `OPENAI_MAX_RETRIES`
  (по умолчанию 0 — резервный запрос делает сам провайдер). Извлечение вакансии при таймауте
  или обрыве соединения повторяется один раз на уровне сервиса. Ошибки SDK и сети превращаются
  в `LLMError`; HTTP-контур отвечает 502 с понятным текстом, причина пишется в лог.

## Agent Harness

- `app/agent/deep_harness.py` — основной harness: `deepagents.create_deep_agent` (цикл агента),
  лимиты (`AGENT_MAX_STEPS`, `AGENT_TOKEN_BUDGET`, `AGENT_TIMEOUT_SECONDS`), checkpointer по `thread_id`.
- `app/agent/middleware.py` — наши правила в цикле: аудит каждого вызова LLM и инструмента
  в таблицу `agent_actions`, остановка по лимитам, возврат ошибок инструментов модели.
- `app/agent/langchain_model.py` / `langchain_tools.py` — адаптеры: наш `LLMProvider` и реестр
  Tools (JSON Schema) для LangChain/Deep Agents.
- Агент получает дефолтный состав Deep Agents: инструменты файловой системы (управление
  контекстом) и сабагента `task`.
- `app/agent/analysis_tools.py` — доменные инструменты: `extract_vacancy_requirements`,
  `extract_resume_skills`, `get_vacancy_requirements`, `get_user_skill_state`,
  `query_skill_dependencies`, `update_skill_proficiency`, `compute_vacancy_gaps`.
  Инструменты собираются под конкретного пользователя и сессию БД: `user_id` не приходит
  от модели, поэтому агент не может прочитать или изменить чужие данные.

## Онтология и граф знаний

- `app/ontology/topics.py` — онтология v3: 90 атомарных тем с описаниями, алиасами и пререквизитами
  (`REQUIRES`); описания используются как текст для эмбеддингов при нормализации навыков.
- `app/ontology/graph.py` — операции над графом: поиск циклов, топологический порядок,
  транзитивные пререквизиты.
- `app/ontology/seed.py` — идемпотентный сид: темы, рёбра и алиасы синхронизируются
  точно; provisional-темы и auto-алиасы сид не удаляет.

```powershell
uv run python -m app.ontology.seed    # засеять онтологию (нужна запущенная БД)
```

Банк вопросов:

```powershell
uv run python -m app.questions.seed --all --dry-run   # оценка: 90 тем × 3 сложности
uv run python -m app.questions.seed --all             # полная генерация, идемпотентно
uv run python -m app.questions.seed --topics oop,algorithms --difficulties 1,3,5
```

Полный прогон — около 270 вызовов LLM и 300–350 тыс. токенов; повторный запуск
добирает только отсутствующие вопросы.

Перенос банка из локальной БД в облачную:

```powershell
uv run python -m app.maintenance.import_questions --dry-run   # отчёт без записи
uv run python -m app.maintenance.import_questions             # импорт
```

Темы сопоставляются по `topics.key`; отсутствующие создаются как provisional
(`origin = import`). Дубликаты определяются по ключу темы, сложности и
нормализованному тексту, поэтому повторный запуск ничего не вставляет.
Target по умолчанию — `DATABASE_URL_UNPOOLED`.

Онтология — словарь верхнего уровня, а не фильтр: для навыка без темы создаётся
provisional-тема, запись в `topic_aliases` и кандидат в `topic_candidates` на ревью.
Новые названия не остаются с `topic_id = NULL`; миграция `c9a1d2e3f4b5` заполняет
исторические NULL и делает `topic_id` обязательным. Лимит `AUTO_TOPIC_LIMIT`
(по умолчанию 10) отправляет overflow в одну review-тему, а авто-ревью разбирает
её кандидатов по одному: каждый получает собственную тему, отказ уходит в
«Прочее». Повторное упоминание навыка увеличивает `occurrences` и
число источников даже у существующей provisional-темы — по этим данным работает
правило approve.

После сохранения вакансии или резюме проверяются все provisional-темы, которых
коснулся документ, включая совпавшие через fuzzy/embedding. В индекс для правил
и LLM входят и canonical, и provisional-темы, поэтому новый навык видит уже
существующие в БД темы и сливается с ними вместо создания дубликата. Точный
alias и высокая семантическая близость дают merge, повторяющиеся упоминания в
двух и более документах — approve, спорные темы уходят в DeepSeek с порогом
уверенности. Решение `keep` не остаётся пользователю: тема сливается с общей
canonical-темой «Прочее (авто-ревью)». Provisional-статус остаётся только при
недоступной LLM. Автопроверка best-effort и не ломает загрузку документа.
Настройки: `ONTOLOGY_AUTO_REVIEW_ENABLED`, `ONTOLOGY_AUTO_REVIEW_MIN_CONFIDENCE`,
`ONTOLOGY_AUTO_MERGE_SIMILARITY`, `ONTOLOGY_AUTO_APPROVE_MIN_DOCUMENTS`,
`ONTOLOGY_AUTO_REVIEW_MAX_TOPICS`.

## Анализ и нормализация

- `app/services/gaps.py` — gap-анализ: разрывы, `critical_readiness`, `average_gap`,
  рекомендации «что подтянуть».
- `app/services/plans.py` — план из слабых мест: разрывы, слабые и незатронутые темы
  интервью, низкий уровень профиля; отпечаток источника не даёт пересоздать план без изменений.
- `app/services/interview.py` — адаптивное интервью по вакансии: очередь тем,
  сложность по ответу, follow-up и оценка по рубрике. LLM возвращает разбор
  `correctness/coverage/depth` с важностью эталонных пунктов, сервис считает score и применяет caps;
  повторный вызов — только при `confidence < 0.45`; ответ модели компактный;
  пустой ответ повторяется один раз.
- `app/services/progress.py` — агрегаты дашборда и живой прогресс плана.
- `app/services/vacancy_level.py` — уровень вакансии: заголовок важнее ответа модели,
  без уровня — медиана требований; диапазон сложности интервью.
- `app/services/questions.py` — банк вопросов: дедуп по fingerprint, случайная выборка.
- `app/services/documents.py` — извлечение текста из PDF/DOCX для `POST /resumes/upload`:
  лимит 5 МБ, защита от zip-бомб, отказ для сканов без текстового слоя.
- `app/questions/quiz.py` — варианты ответа и пояснения для тестов, ленивая генерация и кэш.
- `app/services/analysis.py` — извлечение требований вакансии и навыков резюме
  (`extract_vacancy_requirements`, `extract_resume_skills`) через структурированный вывод LLM:
  JSON Schema, значения вне 0..100 обрезаются, пустые навыки отбрасываются.
- `app/services/normalization.py` — сопоставление навыка с темой онтологии:
  `exact` → `alias` → нечёткое совпадение → косинусная близость (`embedding`).
  Нормализация учитывает регистр, пунктуацию и кириллические омоглифы («ООП» = «OOP»).
- `app/services/topics.py` — индекс canonical/provisional-тем и алиасов из БД
  (`load_topic_index`), индекс пакета (`load_packaged_topic_index`) и
  `resolve_or_create_topics()` — гарантия `topic_id` для каждого навыка.
- `app/services/evaluation.py` — метрики качества извлечения (precision / recall / F1).
- `app/services/ontology_review.py` — approve/reject/merge provisional-тем; merge
  переносит навыки, состояния профиля, алиасы, кандидатов и рёбра `REQUIRES`.
  CLI: `uv run python -m app.ontology.review list|auto|approve|reject|merge`.
- `app/services/ontology_auto_review.py` — автоматическое ревью provisional-тем:
  правила merge/approve, LLM только для спорных случаев, аудит с `actor="auto"`,
  best-effort вызов после сохранения вакансии/резюме.
- `app/services/profile.py` — запись документов и профиль знаний: `analyze_vacancy` /
  `save_vacancy_analysis`, `analyze_resume` / `save_resume_analysis`, `rebuild_profile`,
  `get_profile`, `compute_gaps`, `update_skill_proficiency`, `weighted_estimate`.
  Навыки без темы не теряются: для них создаётся provisional-тема и кандидат на ревью,
  поэтому новые строки всегда имеют `topic_id`.

### Профиль знаний и gap-анализ

- Оценка уровня по теме объединяется взвешенно по источнику: `manual 1.0`, `interview 0.9`,
  `resume 0.6`. Уверенность растёт по формуле независимых свидетельств
  `1 − Π(1 − c_i)` и ограничена `0.95`.
- Пересборка профиля по резюме не занижает более сильные источники (`interview`, `manual`):
  резюме обновляет только срез, построенный по резюме.
- `coverage_all` — взвешенное покрытие всех требований, включая provisional;
  `confirmed_readiness` — только canonical-требования (`null`, если их нет).
  Дополнительно отдаются `provisional_count`, `provisional_weight`, `confirmed_weight`.
- `proficiency` — эффективный уровень для readiness; уверенность и источник хранятся рядом.
- Группы требований: `OR` засчитывается по лучшему варианту, `AND` — по минимуму;
  `requirement_group` / `requirement_logic` сохраняются в `vacancy_skills`.
- `criticality` (`must_have` / `nice_to_have`) сохраняется в `vacancy_skills`;
  gap-анализ отдаёт `critical_count`, `critical_weight`, `critical_gap_count`.
- В профиле и разрывах есть `status` / `topic_status`; UI показывает непроверенные
  темы отдельно и помечает их «на проверке».
- `POST /analysis` не вызывает LLM: извлечение выполняется при загрузке документов.

## Эмбеддинги

- `app/embeddings/` — слой эмбеддингов: `none` (по умолчанию), `local` (ONNX-модель
  в процессе, без внешних сервисов) и `mock` (тесты).
- Локальная модель: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 измерения,
  понимает русский). Ставится отдельной экстра-группой и не тянется в базовый образ:

```powershell
uv sync --extra embeddings
uv run python -c "from app.embeddings import create_embedding_provider; from app.core.config import Settings; print(create_embedding_provider(Settings(embedding_provider='local')).available)"
```

- Без эмбеддера нормализация продолжает работать по алиасам и нечёткому совпадению —
  провайдер просто сообщает `available = False`.

## Качество извлечения

Golden-набор лежит в `tests/fixtures/extraction_golden.py`: тексты документов, записанные ответы
модели, эталонные навыки и ожидаемые темы. Тесты проверяют весь конвейер детерминированно,
а скрипт меряет качество на живой модели:

```powershell
uv run python scripts/eval_extraction.py --min-f1 0.8 --show-skills
```

Для живого прогона нужен `LLM_PROVIDER=openai` с ключом DeepSeek и моделью.

## Демо-данные

```powershell
uv run python -m scripts.seed_demo
```

Пользователь `demo@agenthr.dev`, пароль `Demo12345`, профиль, вакансия и план.
Скрипт идемпотентен.

## Тесты и линтер

```powershell
uv run pytest
uv run ruff check .
```

Сквозной сценарий M2 на уровне API — `tests/test_e2e_scenario.py`: вакансия → резюме →
профиль знаний → разрывы → `/analysis` → новая вакансия с переиспользованием профиля
(LLM подменена детерминированной заглушкой).

Планы и интервью покрыты точечно: `tests/test_plans.py` (повторный план),
`tests/test_interviews.py` (план/вакансия, SSE, ответы), `tests/test_analysis_retry.py`
(повтор извлечения вакансии после таймаута).

## Миграции

```powershell
uv run alembic upgrade head                        # применить все миграции
uv run alembic current                             # текущая ревизия
uv run alembic downgrade base                      # откатить всё
uv run alembic revision --autogenerate -m "..."    # новая миграция по моделям
```

URL БД берётся из настроек (`backend/.env`, переменная `DATABASE_URL`); в коде есть локальный
дефолт. Применённые миграции вручную не редактируются.

## Структура

- `app/main.py` — точка входа FastAPI: роутеры, `/health`, `/health/db`, обработчик `LLMError`
- `app/api/` — роутеры (`routes/auth.py`, `routes/users.py`, `routes/vacancies.py`,
  `routes/resumes.py`, `routes/profile.py`, `routes/analysis.py`), зависимости (`deps.py`),
  маппинг доменных объектов в схемы (`mappers.py`)
- `app/core/config.py` — настройки (pydantic-settings, читает `.env`)
- `app/core/security.py` — argon2-хеши паролей, выпуск/проверка JWT
- `app/agent/` — harness на Deep Agents, реестр Tools (JSON Schema), middleware аудита/лимитов,
  доменные инструменты (`analysis_tools.py`)
- `Dockerfile` — образ backend (uv, без dev-зависимостей)
- `docker/entrypoint.sh` — старт контейнера: `alembic upgrade head` → сид онтологии → uvicorn
- `app/db/session.py` — async-движок, фабрика сессий, зависимость `get_db`
- `app/db/base.py` — базовый класс моделей (`Base`)
- `app/llm/` — слой LLM: `base.py` (интерфейс), `mock.py`, `openai.py`, `factory.py`
- `app/models/` — ORM-модели (`User`, `AgentAction`, `OntologyReviewAction`, `Topic`,
  `TopicAlias`, `TopicPrerequisite`, `TopicCandidate`, `Vacancy`, `VacancySkill`, `Resume`,
  `ResumeSkill`, `UserSkillState`)
- `app/ontology/` — онтология v3, операции над графом зависимостей, идемпотентный сид
- `app/embeddings/` — слой эмбеддингов (none / local ONNX / mock)
- `app/services/` — сервисный слой: анализ (извлечение), нормализация, профиль и gap-анализ,
  метрики качества
- `app/schemas/` — Pydantic-схемы (`auth.py`, `analysis.py`)
- `alembic/` — миграции (async), `alembic/versions/`
- `scripts/eval_extraction.py` — eval качества извлечения на живой модели
- `tests/` — тесты (pytest + httpx2, интеграционные требуют запущенную БД); общие фикстуры —
  `tests/conftest.py` (пользователь API, второй пользователь, заглушка LLM по имени схемы)

## Безопасность (важно)

`JWT_SECRET_KEY` в коде — только dev-дефолт; в продакшене обязательно задавать через окружение.
Refresh-токены stateless: отзыв до истечения не поддерживается (осознанный компромисс MVP).
Ключ `OPENAI_API_KEY` (DeepSeek или другого OpenAI-совместимого провайдера) — только через окружение.

Дальше по плану (см. `AGENTS.md`): M4 — адаптивная сложность и follow-up вопросы
(`next_question`, `adjust_difficulty`), затем отчёты по сессиям.
