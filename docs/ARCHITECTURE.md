# ARCHITECTURE — AgentHR

> Навигация: [`AGENTS.md`](../AGENTS.md) → [`PROJECT_MAP.md`](PROJECT_MAP.md) →
> **ARCHITECTURE.md** (этот файл). План — [`ROADMAP.md`](ROADMAP.md),
> решения — [`DECISIONS.md`](DECISIONS.md).
>
> Документ описывает систему на двух уровнях: **Факт** — что реально реализовано;
> **План** — что зафиксировано в roadmap, но кода ещё нет. Не смешивай уровни.

---

## 1. Обзор архитектуры

M0–M2 закрыты: инфраструктура (PostgreSQL 16 + pgvector в Docker Compose),
backend (FastAPI, JWT, слой LLM, Deep Agents, tools, аудит, миграции, тесты),
frontend (SPA со входом/регистрацией, загрузка резюме файлом или текстом, профиль
знаний и проверка вакансии с gap-анализом).
Онтология: provisional-темы, backfill, CLI-ревью, две метрики покрытия, группы
`AND/OR`, criticality и автоматическое ревью тем. Добавлены планы подготовки и
банк вопросов: тесты по темам плана, 10 вопросов с вариантами ответа и разбором.
Основной LLM — DeepSeek (`deepseek-flash`, режим `json_object`). Следующий этап —
адаптивные тесты, затем M3 (сессия интервью).

Целевая архитектура — агентская система (не чат-бот): `LLM + Agent Harness + Tool Calling +
граф знаний + персистентная память + адаптивное обучение`.

Далее каждый раздел разделён на «Факт» и «План».

---

## 2. Контекст системы

**Факт.** Система = PostgreSQL + backend-сервер + SPA на машине разработчика.
Пользователь входит (JWT), загружает резюме (текстом или файлом PDF/DOCX), получает
профиль знаний с коэффициентами 0–100, затем загружает вакансию и получает разрывы и
две метрики покрытия. Backend подключён к БД (asyncpg), хранит пользователей,
документы, навыки, темы, provisional-темы, аудит и срез профиля. CORS разрешает
запросы с dev-сервера frontend.

**План.** Пользователь проходит сценарий из 7 шагов: загрузка резюме → профиль знаний →
загрузка вакансии → анализ уровня → персональный план подготовки → тренировочные
интервью → анализ ошибок → продолжение с накопленной памятью
([`README.md`](../README.md), [`AGENTS.md`](../AGENTS.md) §1).

---

## 3. Высокоуровневая архитектура

### 3.1 Факт (реализовано)

```text
Машина разработчика
   ├── docker compose up -d (infra/) ──▶ agenthr-postgres (pgvector/pgvector:pg16)
   │                                         │ named volume
   │                                         ▼
   │                                     postgres_data (данные переживают перезапуск)
   │                                         ▲
   │                                         │ asyncpg
   ├── docker compose up -d (infra/) ──▶ agenthr-api (образ из backend/Dockerfile) ──▶ FastAPI (backend/app)
   │        (альтернатива: uv run uvicorn app.main:app в backend/ — локальный запуск)
   │                                                 - entrypoint контейнера: alembic upgrade head → uvicorn
   │                                                 - GET /health, /health/db
   │                                                 - POST /auth/register, /auth/login, /auth/refresh
   │                                                 - GET /me (Bearer access)
   │                                                 - CORS: http://localhost:5173
   │                                                 - слой LLM: MockProvider / OpenAIProvider (app/llm/)
   │                                                 - Agent Harness: Deep Agents + middleware аудита/лимитов (app/agent/)
   │                                                 - модели User, AgentAction, Topic, Vacancy, Resume, UserSkillState (app/models/)
   │                                                 - Alembic-миграции (pgvector, users, agent_actions, граф знаний и документы)
   │                                                 - онтология v3: 90 тем, 75 пререквизитов, идемпотентный сид (app/ontology/)
   └── npm run dev (frontend/) ──▶ Vite dev-сервер (SPA)
                                     - /login: регистрация и вход через REST API
                                     - /: дашборд — /me через TanStack Query, выход
                                     - токены (access/refresh) в localStorage
                                     │
                                     └── REST (fetch) ──▶ Backend API
```

### 3.2 Схема компонентов

```text
Frontend (React SPA)
    │ REST + SSE (фидбек интервью)
Backend API (FastAPI)          ← auth, бизнес-логика, владелец БД, запуск сессий
    │
    ├── Agent Harness (Deep Agents) ──► LLM Agent
    │        │ Tool Calls                 │
    │        ▼                            │
    │   Tools (реестр) ◄──────────────────┘   ← только tools трогают данные
    │
    ├── Knowledge Graph (Postgres: topics + prerequisites + user_skill_states)
    ├── Vector Store (pgvector)
    └── Database (PostgreSQL: сессии, ответы, оценки, audit-лог)
```

---

## 4. Компоненты

### Инфраструктура (Факт)

**Location:** `infra/`

**Ответственность:** предоставить локальные БД и API для разработки.

**Основные компоненты:** `docker-compose.yml` (сервисы `postgres` и `api`), `.env.example` /
`.env` (параметры подключения и настройки API), `README.md` (инструкции); образ API собирается
из `backend/Dockerfile`.

**Зависимости:** Docker Desktop; `backend/Dockerfile` для сервиса `api`; внешних сервисов нет.

**Потребители:** разработчики; backend (в контейнере — через `postgres:5432`, локально —
через `localhost:${POSTGRES_PORT}`); frontend (API по `localhost:${API_PORT}`).

**Ограничения:** данные в named volume; удаление — только `docker compose down -v`; порт на хосте
по умолчанию `5433` (5432 часто занят локальным PostgreSQL) и может конфликтовать с другими
проектами Docker; образ API пересобирается после изменения кода (`up -d --build`).

### Backend (каркас, auth, слой LLM и Agent Harness реализованы)

**Location:** `backend/`

**Реализовано:** FastAPI-точка входа `app/main.py` (health-эндпоинты, CORS, подключение
роутеров, обработчик `LLMError` → 502), JWT-аутентификация (`app/api/`: `register`, `login`,
`refresh`, `/me`; `app/core/security.py`: argon2id + PyJWT), слой LLM (`app/llm/`:
провайдер-агностичный интерфейс `LLMProvider`, `MockProvider` для тестов без сети,
`OpenAIProvider` — function calling и структурированный вывод по JSON Schema с режимами
`json_schema` / `json_object` / `prompt` (основной провайдер — DeepSeek, `json_object`);
фабрика по `LLM_PROVIDER`), доменные REST-эндпоинты
(`/vacancies`, `/resumes`, `/profile`, `/profile/gaps`, `/analysis`), сервисный слой
(`app/services/`: извлечение, нормализация, профиль знаний и gap-анализ), настройки
`app/core/config.py` (pydantic-settings), слой БД `app/db/` (async-движок, фабрика сессий,
`get_db`, `Base`), модели графа знаний и документов (`app/models/`), схемы (`app/schemas/`),
миграции Alembic (`alembic/`), тесты `tests/`; контейнеризация — `backend/Dockerfile` и
`backend/docker/entrypoint.sh` (миграции применяются при старте контейнера).

**Ответственность по плану:** остальные модели и схема БД, доменные REST API, сервисный слой,
запуск агентских сессий, трансляция стрима; владелец БД (??. §4).

**Стек:** Python 3.13, FastAPI, SQLAlchemy 2 (async) + asyncpg, Alembic, PyJWT, pwdlib (argon2),
openai, Deep Agents (LangGraph + LangChain core); образ — `python:3.13-slim` + uv.

### Frontend (экраны M3 реализованы)

**Location:** `frontend/`

**Реализовано:** SPA на Vite + React 19 + TypeScript; Tailwind CSS 4; shadcn/ui (Base UI);
роутинг react-router 8 (`/` — дашборд, `/login` — вход/регистрация, `/profile` — профиль
знаний и загрузка резюме, `/vacancies/new` — проверка вакансии, `/vacancies/:id` — карточка
вакансии, `/plans/:id` — план подготовки, `/interviews/:id` — интервью, 404); TanStack Query;
типизированный API-клиент `src/api/client.ts` (типы из OpenAPI — `src/api/schema.d.ts`,
генерация `npm run generate:api`); хранение токенов (`src/lib/tokens.ts`, localStorage) и
сброс сессии при 401 (`src/lib/useAuthToken.ts`); экран `/login` с регистрацией и понятными
ошибками; дашборд с `/me`, списком вакансий, шагами «резюме → вакансия» и выходом;
`/profile` с загрузкой резюме файлом PDF/DOCX или текстом, темами 0–100, источником и
уверенностью, подсветкой пробелов по выбранной вакансии; `/vacancies/new` с загрузкой
только вакансии и оценкой по готовому профилю (коэффициент, разрыв, достаточно/нет);
`/plans/:id` с темами плана и тестом из 10 вопросов; `/interviews/:id` с карточками
«Вопрос / Ответ / Анализ / Упущено», SSE-фидбеком, итоговым отчётом и запуском новой сессии;
`/reports/:id` с полным отчётом, метриками рубрики и разбором вопросов; дашборд с готовностью,
фокусом развития, активным интервью, последним интервью, прогрессом плана и историей;
неотправленный черновик ответа сохраняется в `localStorage`; таймер вопроса и голосовой
ввод через GigaAM с редактируемым текстом; кнопка интервью на карточке вакансии; сворачиваемые разделы профиля с запоминанием состояния;
навигация с отдельной вкладкой «Дашборд» и подсветкой активного пункта; состояния
loading/error/empty/ready; зафиксированные версии зависимостей; линтер oxlint.

**Ответственность по плану:** отчёт по сессии (`/reports/:id`) — M5
([`ROADMAP.md`](ROADMAP.md)).

**Ограничения:** без state-менеджеров (TanStack Query + `useState`), без анимаций и кастомных
визуализаций; UI — только shadcn/ui; версии зависимостей фиксированы.

### Agent Harness и Tools (реализовано)

**Реализовано:** реестр Tools с JSON Schema и валидацией (`app/agent/tools.py`); основной цикл
агента — на **Deep Agents** (`app/agent/deep_harness.py`: `create_deep_agent` поверх LangGraph,
checkpointer `InMemorySaver` по `thread_id`, статусы `completed` / `max_steps` / `token_budget` /
`timeout` / `llm_error`); наши правила встроены middleware (`app/agent/middleware.py`):

- `AuditMiddleware` — каждый вызов модели (шаг, токены) и каждый вызов инструмента (аргументы,
  результат, длительность, статус) пишется в `agent_actions` (`app/agent/audit.py`);
- `LimitsMiddleware` — остановка цикла по числу шагов (`AGENT_MAX_STEPS`) и бюджету токенов
  (`AGENT_TOKEN_BUDGET`) с понятным сообщением; таймаут прогона — `AGENT_TIMEOUT_SECONDS`;
- ошибка инструмента (валидация, таймаут, исключение обработчика) возвращается модели как
  `ToolMessage(status="error")` — цикл не прерывается.

Инструменты реестра попадают в агент через адаптер `app/agent/langchain_tools.py` (JSON Schema
передаётся модели дословно), а наш провайдер-агностичный слой LLM — через `app/agent/langchain_model.py`
(`BaseChatModel` поверх `LLMProvider`, включая `MockProvider` в тестах). Контракт результата прогона —
`app/agent/result.py`.

**Ограничение:** checkpointer пока в памяти — при рестарте процесса состояние потоков теряется
(PostgreSQL-checkpointer — отдельный шаг). Агент работает с дефолтным составом Deep Agents:
файловая система (управление контекстом) и сабагент `task` включены (решение команды от окт. 2026).

Целевая роль: harness — состояние, маршрутизация tool-calls, лимиты, audit-лог;
Tools — типизированные функции, единственный способ агента дотянуться до данных
(??. §4, §3.2–3.3). Слой LLM готов (`app/llm/`).

### Граф знаний и векторный слой (частично реализовано)

**Факт:** созданы таблицы `topics` (ключ, название, описание, алиасы, версия онтологии,
флаг автосозданной темы), `topic_prerequisites` (ребро `REQUIRES`), `topic_candidates`
(навыки вне онтологии — пул тем на ревью) и `user_skill_states` (срез профиля по
паре «пользователь × тема»). Онтология v3 — 90 атомарных тем и 75 рёбер `REQUIRES`,
сид идемпотентен (`app/ontology/`); состав и ограничения — в [`ONTOLOGY.md`](ONTOLOGY.md). Слой эмбеддингов (`app/embeddings/`): локальная ONNX-модель
(multilingual MiniLM, 384 измерения) без внешних сервисов, с деградацией к alias и
нечёткому совпадению, если пакет не установлен.

Профиль знаний материализуется в `user_skill_states`: оценки объединяются взвешенно по
источнику (`manual` > `interview` > `resume`), уверенность считается по
независимым свидетельствам и ограничена `0.95`. Gap-анализ (`compute_gaps`) считает разрывы
«требуется − есть» с учётом групп `AND`/`OR` и критичности `must_have`;
`coverage_all` включает provisional-темы, `confirmed_readiness` — только canonical.
Непроверенные темы помечаются `status` / `topic_status`, а навыки вне словаря
показываются отдельно (`unmatched_count`).

**План:** таблица `embeddings` — на неделе 7 ([`ONTOLOGY.md`](ONTOLOGY.md)); планировщик
маршрута по графу и адаптация интервью — M3–M4.

---

## 5. Потоки данных

**Факт:** поток A (onboarding) реализован по M2: загрузка вакансии → `extract_vacancy_requirements`
(структурированный вывод LLM) → нормализация к онтологии (`exact → alias → fuzzy → embedding`)
→ запись `vacancies` / `vacancy_skills`; загрузка резюме → `extract_resume_skills` → запись
`resumes` / `resume_skills` → пересборка профиля (`user_skill_states`); gap-анализ считает
разрывы и готовность к вакансии. Навыки вне онтологии сохраняются с `topic_id = NULL` и
попадают в `topic_candidates`. Golden-набор и eval-скрипт меряют качество извлечения.
Поток аутентификации: регистрация → argon2-хеш → `users`; логин → проверка хеша → пара
JWT-токенов в SPA; дашборд → `GET /me` с access-токеном.

**План** (??. §5):

- **A. Onboarding:** расширение онтологии по кандидатам и ревью новых тем — по мере накопления данных.
- **B. Планирование:** «требуется вакансией − текущий уровень» → gap-анализ → приоритизированный
  план (gap-анализ готов, план — M3).
- **C. Интервью (реалтайм):** генерация вопроса → ответ → `evaluate_answer` → обновление графа →
  `adjust_difficulty` → следующий вопрос → `save_interview_result` + отчёт.
- **D. Память:** старт с `load_user_profile`; накопленный профиль переиспользуется между вакансиями
  (профиль и инструмент `get_user_skill_state` готовы, агентский цикл — M3–M4).

---

## 6. Поток запроса

**Backend** — маршруты в `backend/app/api/routes/` и `backend/app/main.py`:

- `GET /health` — статус и окружение (без обращения к БД);
- `GET /health/db` — `SELECT 1` через `get_db`: 200 / 503;
- `POST /auth/register` — валидация → argon2-хеш → `INSERT` (409 при занятом email);
- `POST /auth/login` — проверка пароля (401 при ошибке) → пара access/refresh-токенов;
- `POST /auth/refresh` — проверка refresh-токена → новая пара;
- `GET /me` — `get_current_user`: Bearer → проверка access-JWT → `SELECT` пользователя → 200/401;
- `POST /vacancies` — LLM извлекает требования → нормализация к онтологии → запись
  `vacancies` / `vacancy_skills` → 201; 422 при нечитаемом ответе модели, 502 при недоступной LLM;
- `GET /vacancies`, `GET /vacancies/{id}` — список (без навыков) и карточка с навыками;
- `POST /resumes` — извлечение навыков → запись `resumes` / `resume_skills` → пересборка профиля;
- `POST /resumes/upload` — файл PDF/DOCX (`multipart/form-data`) → извлечение текста →
  `resumes` / `resume_skills` → пересборка профиля; файл не сохраняется;
- `GET /resumes`, `GET /resumes/{id}` — список и карточка резюме;
- `GET /profile` — срез `user_skill_states` + навыки вне онтологии;
- `GET /profile/gaps?vacancy_id=...` — разрывы, метрики и рекомендации к вакансии;
- `POST /plans`, `GET /plans`, `GET /plans/{id}` — планы подготовки из тем резюме;
  повторный запрос при неизменном профиле возвращает существующий план с 200 и `reused=true`;
- `GET /plans/{id}/progress` — живой прогресс плана по текущему профилю, тестам и интервью;
- `GET /dashboard?vacancy_id=...` — готовность, фокусные пробелы, незавершённое интервью,
  история, прогресс плана, темы к повторению и активность;
- `GET /questions?topic_key=...` — случайные вопросы банка по теме и сложности;
- `POST /questions/quiz` — тест из 10 вопросов с вариантами ответа; при нехватке
  вопросов в банке темы они генерируются лениво перед стартом;
- `POST /questions/quiz/grade` — проверка ответов и разбор;
- `GET /questions/quiz/{topic_key}/result` — сохранённый результат; повторный тест запрещён;
- `POST /interviews` — интервью по требованиям конкретной вакансии (`vacancy_id`) и **первый**
  вопрос; если активная сессия по вакансии уже есть, возвращается она с HTTP 200 и сохранёнными
  ответами; у каждого вопроса есть `deadline_at` (по умолчанию 5 минут), очередь тем хранится
  в `interview_sessions.topic_plan`, темы берутся только из `vacancy_skills`, требование
  сохраняется в `interview_turns.context`; интервью по плану не создаётся;
- `GET /interviews`, `GET /interviews/{id}` — история и карточка интервью;
- `GET /interviews/{id}/report` — итоги завершённого интервью: score/level, дельта к прошлому
  интервью, средние `correctness/coverage/depth`, сильные темы, что подтянуть и незатронутые
  темы вакансии; `roadmap` хранит снимок плана и пересчитывает прогресс по текущим
  подтверждённым уровням; до финиша — 409;
- `POST /interviews/{id}/answers` — REST-ответ; после оценки выбирается следующий вопрос:
  сложность меняется на шаг по ответу, при слабом ответе добавляется follow-up;
  оценка считается по рубрике (`correctness`, `coverage`, `depth`, `relevance`,
  `point_assessments` с `importance`, `critical_errors`, `confidence`) с caps, разбор
  хранится в `interview_turns.score_breakdown`; второй вызов — только при
  `confidence < 0.45`; SSE-событие `evaluation` сразу отдаёт score и сессию, не дожидаясь
  потока; потоковый разбор привязан к отвеченному вопросу;
- `POST /transcriptions` — multipart-аудио, проверка владельца и активного вопроса,
  пересылка в отдельный STT-сервис GigaAM; аудио не сохраняется;
- таймаут: `deadline_at` на каждом ходе, `answer_mode` (`text`/`voice`), после дедлайна
  обычный ответ отклоняется, таймаут фиксируется как `expired`;
- `POST /analysis` — документы, профиль и разрывы одним ответом; LLM не вызывается.

Доменные эндпоинты защищены `get_current_user` и изолированы по владельцу: обращение к чужому
документу возвращает 404. `LLMError` обрабатывается глобально — 502 с понятным текстом,
причина пишется в лог.

**Frontend** — поток входа:

```text
Форма /login
   └── src/api/client.ts ──▶ POST /auth/login (или /auth/register → /auth/login)
          ├── успех ──▶ saveTokens(localStorage) ──▶ редирект на /
          └── ошибка ──▶ ApiError(status) ──▶ сообщение в форме

Дашборд /
   └── useQuery(['me']) ──▶ GET /me (Bearer access)
   └── useQuery(['vacancies']) ──▶ GET /vacancies
          ├── 200 ──▶ «Вы вошли как …» + список вакансий + «Выйти»
          ├── 401 ──▶ очистка токенов ──▶ «Сессия истекла»
          └── нет токена ──▶ «Вы не вошли в аккаунт» + ссылка на /login

Проверка вакансии /vacancies/new
   └── POST /vacancies ──▶ GET /profile/gaps?vacancy_id=…
          ├── успех ──▶ требования, готовность, коэффициенты и разрывы на экране
          └── ошибка ──▶ сообщение (422/502/сеть), введённый текст сохранён

Профиль /profile
   └── POST /resumes (текст) или POST /resumes/upload (PDF/DOCX)
   └── GET /profile + GET /vacancies ──▶ GET /profile/gaps?vacancy_id=…
          ├── 200 ──▶ темы 0–100, пробелы, навыки вне онтологии
          └── пусто ──▶ «Профиль пока пуст» + форма загрузки резюме
```

**Факт:** стриминг фидбека интервью — SSE (`/interviews/{id}/answers/stream`);
эндпоинты плана и интервью реализованы в M3. WebSocket не используется.

---

## 7. Слой данных

**Факт:**

- СУБД: PostgreSQL 16 в контейнере `agenthr-postgres` (образ `pgvector/pgvector:pg16`).
- Расширение `vector` создаётся миграцией Alembic `6d7c8a1b787e`
  (`CREATE EXTENSION IF NOT EXISTS vector`; откат удаляет расширение).
- Таблица `users` создаётся миграцией `68cf3aa5da9d`: `id` (UUID, `gen_random_uuid()`),
  `email` (уникальный), `password_hash` (argon2id-хеш), `created_at` (`timestamptz`, `now()`).
  ORM-модель — `backend/app/models/user.py`.
- Таблица `agent_actions` (миграция `22cd6bbf10ed`) — аудит-лог действий агента: шаг, tool,
  аргументы/результат (JSONB), статус, токены, длительность; `session_id` без FK (до недели 5).
  ORM-модель — `backend/app/models/agent_action.py`.
- Миграция `40b5a867f0dc` — граф знаний и документы:
  - `topics` — тема онтологии: `key` (уникальный), `name`, `description` (текст для эмбеддингов),
    `category`, `aliases` (JSONB), `ontology_version`, `is_auto_generated`;
  - `topic_prerequisites` — ребро `REQUIRES` (`topic_id` → `prerequisite_id`), запрет саморебра;
  - `topic_candidates` — навык вне онтологии: уникальный `normalized_name`, `occurrences`,
    `sources` (JSONB), `status` (new/approved/rejected/merged);
  - `vacancies` / `vacancy_skills` — вакансия пользователя и её навыки (`required_level` 0–100,
    `weight`, `confidence`, `match_method`; `topic_id` — NULL, если навык не сопоставлен;
    `vacancies.level` — извлечённый уровень позиции);
  - `resumes` / `resume_skills` — резюме пользователя и его навыки (`proficiency` 0–100,
    `confidence`, `evidence`, `match_method`);
  - `user_skill_states` — срез профиля: уникальная пара `(user_id, topic_id)`, `proficiency` 0–100,
    `confidence`, `source`, `evidence` (JSONB), `last_assessed`.
  ORM-модели — `backend/app/models/topic.py`, `vacancy.py`, `resume.py`, `user_skill_state.py`,
  `ontology_review.py`.
- Миграция `b7e4c2a91f30` — provisional-темы и алиасы:
  - `topics.status` (`canonical`/`provisional`/`merged`/`rejected`), `origin`, `canonical_topic_id`;
  - `topic_aliases` — уникальный `normalized_alias` на всю онтологию;
  - `topic_candidates.topic_id` — provisional-тема, созданная для кандидата.
  Для новых документов `topic_id` у навыков всегда заполнен: `resolve_or_create_topics()`
  создаёт provisional-тему в той же транзакции.
- Миграция `c9a1d2e3f4b5` — backfill и обязательный `topic_id`:
  - исторические NULL-навыки привязываются к темам или получают provisional-темы;
  - `resume_skills.topic_id` / `vacancy_skills.topic_id` — `NOT NULL`;
  - FK темы у навыков — `RESTRICT` вместо `SET NULL`;
  - `AUTO_TOPIC_LIMIT` ограничивает число новых тем на документ, overflow идёт
    в одну review-тему.
- Миграция `d1e2f3a4b5c6` — `ontology_review_actions`:
  - аудит `approve` / `reject` / `merge` с source/target, актором и деталями;
  - ревью выполняется CLI `python -m app.ontology.review`.
- Миграция `e2f3a4b5c6d7` — группы требований:
  - `vacancy_skills.requirement_group`, `requirement_logic` (`SINGLE`/`AND`/`OR`);
  - gap-анализ считает `OR` как max, `AND` как min, `SINGLE` как обычное требование.
- Миграция `f3a4b5c6d7e8` — критичность:
  - `vacancy_skills.criticality` (`must_have`/`nice_to_have`);
  - gap-анализ отдаёт `critical_count`, `critical_weight`, `critical_gap_count`;
  - критический гейт — на этапе 6.
- Миграция `a4b5c6d7e8f9` — автоматическое ревью тем:
  - `topics.auto_reviewed_at`, `auto_review_decision` (`approve`/`merge`/`keep`),
    `auto_review_confidence`, `auto_reviewed_occurrences`;
  - после сохранения документа `app/services/ontology_auto_review.py` применяет
    правила merge/approve, затем LLM только для спорных тем;
  - каждое решение — в `ontology_review_actions` с `actor="auto"`; неуверенные
    темы остаются provisional, CLI `python -m app.ontology.review auto` —
    повторный пакетный прогон.
- Миграция `b6d7e8f9a0b1` — планы подготовки:
  - `learning_plans` — план пользователя, опциональная вакансия, статус;
  - `plan_items` — тема плана, позиция, текущий и целевой уровень, приоритет, причина.
- Миграция `c7e8f9a0b1c2` — банк вопросов:
  - `questions` — тема, сложность 1–5, текст, эталонные пункты JSONB, fingerprint;
  - уникальный fingerprint и индекс `(topic_id, difficulty)`.
- Миграции `b5c6d7e8f9a0` / `c6d7e8f9a0b1` — assessment-подсистема, удалена миграцией
  `e8f9a0b1c2d3`; таблицы `assessment_*` и поля `claimed_level` / `verified_level` /
  `evidence_strength` больше не используются.
- Миграция `e9f0a1b2c3d4` — единоразовые результаты тестов:
  - `topic_test_results` — пользователь, тема, score, level, разбор, `completed_at`;
  - уникальная пара `(user_id, topic_id)` не даёт пройти тест повторно;
  - результат обновляет `user_skill_states` (`proficiency`, `source="test"`).
- Миграция `f0a1b2c3d4e5` — интервью:
  - `interview_sessions` — сессия по плану, статус, итоговый score/level;
  - `interview_turns` — вопрос, эталонные пункты, ответ, оценка, разбор;
  - итог обновляет `user_skill_states` с `source="interview"`; фидбек отдаётся SSE.
- Миграция `a1b2c3d4e5f6` — отпечаток профиля плана:
  - `learning_plans.profile_fingerprint` — SHA-256 по `user_skill_states`; при совпадении
    `POST /plans` возвращает существующий план (`reused=true`, HTTP 200).
- Миграция `b2c3d4e5f6a7` — интервью по вакансии:
  - `interview_sessions.vacancy_id` — источник тем, `SET NULL` при удалении вакансии;
  - `interview_turns.context` — исходное требование вакансии для LLM-оценки.
- Миграция `c3d4e5f6a7b8` — уровень вакансии:
  - `vacancies.level` — junior/middle/senior/lead из извлечения; при сохранении заголовок
    вакансии приоритетнее ответа модели; уровень задаёт сложность вопросов интервью.
- Миграция `d4e5f6a7b8c9` — адаптивное интервью:
  - `interview_sessions.max_questions`, `topic_plan` (JSONB) — бюджет и очередь тем;
  - `interview_turns.kind` (`base`/`follow_up`), `parent_turn_id` — уточняющие вопросы.
- Миграция `e5f6a7b8c9d0` — разбор оценки ответа:
  - `interview_turns.score_breakdown` (JSONB) — верность, покрытие, глубина, relevance,
    критические ошибки.
- Миграция `f6a7b8c9d0e1` — таймер ответа:
  - `interview_sessions.answer_seconds` — время на вопрос;
  - `interview_turns.deadline_at`, `answer_mode`.
- Миграция `b8c9d0e1f2a3` — свидетельства уровня:
  - `user_skill_states.evidence_type` (`self_report`/`test`/`interview`);
  - `user_skill_states.verified_level`.
- Миграция `c9d0e1f2a3b4` — повторение тем:
  - `user_skill_states.review_due_at`, `review_interval_days`.
- Подключение: `DATABASE_URL` из `backend/.env` (локальный дефолт в `app/core/config.py`);
  движок и сессии — `backend/app/db/session.py` (asyncpg, `pool_pre_ping`).
- Миграции: Alembic (async-шаблон), URL берётся в `alembic/env.py` из настроек;
  команды — `uv run alembic upgrade head` / `downgrade base` / `current`.
  Цикл upgrade → downgrade → upgrade проверен на локальной БД.

**План** ([`ONTOLOGY.md`](ONTOLOGY.md)–5): остальные таблицы схемы (`interview_sessions`,
`interview_turns`, `learning_plans`, `plan_items`, `embeddings` и др.); ORM-модели
SQLAlchemy 2 (async); `agent_actions` — обязательный audit-лог; граф знаний — реляционная
модель в Postgres с репозиторием-границей (без Neo4j в MVP).

---

## 8. Внешние интеграции

**Факт:** слой LLM реализован и по умолчанию использует `MockProvider` (без сети);
`OpenAIProvider` (официальный SDK) активируется настройками и выполняет живые вызовы при
заданных `OPENAI_API_KEY` и `OPENAI_MODEL`; `OPENAI_BASE_URL` позволяет работать через
OpenAI-совместимый API. Основной провайдер проекта — DeepSeek (`https://api.deepseek.com`,
модель `deepseek-flash`); `LLM_STRUCTURED_MODE=json_object` передаёт схему в промпте, так как
DeepSeek не поддерживает `response_format=json_schema`. Загрузка вакансии и резюме вызывает
модель из HTTP-контура (`POST /vacancies`, `POST /resumes`); `POST /analysis` модель не вызывает.
В режиме `json_schema` структурированный вывод сначала использует штатную схему, при отказе
API повторяется с описанием схемы в промпте. Ошибки SDK и сети превращаются в `LLMError` → 502.
Извлечение вакансии при таймауте или обрыве соединения повторяется один раз на уровне сервиса;
резюме повторно не отправляется.
Frontend и backend связаны по REST (CORS-разрешение для dev-сервера).

**План** ([`ROADMAP.md`](ROADMAP.md)):

| Параметр | Значение |
|---|---|
| Integration | LLM-провайдер (DeepSeek, OpenAI или совместимый API; запасной — Anthropic), провайдер-агностичный слой |
| Purpose | анализ, планирование, генерация вопросов, оценка ответов |
| Location | `backend/app/llm/`; вызовы из сервисного слоя и (далее) из агентского цикла |
| Configuration | `LLM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL`, `LLM_STRUCTURED_MODE`, таймауты/повторы |
| Data exchanged | тексты промптов/ответов, структурированный JSON (tool-calls, оценки) |
| Failure handling | таймаут запроса, один резервный запрос без strict-схемы, 502 в API, audit-лог |

---

## 9. Конфигурация

**Факт** — `infra/.env` (копия `infra/.env.example`, в git не попадает):

| Переменная | Назначение | Секрет |
|---|---|---|
| `POSTGRES_USER` | логин суперпользователя контейнера | да |
| `POSTGRES_PASSWORD` | пароль | да |
| `POSTGRES_DB` | имя базы, создаваемой при инициализации | нет |
| `POSTGRES_PORT` | порт БД на хосте (по умолчанию `5433`) | нет |
| `API_PORT` | порт API-контейнера на хосте (по умолчанию `8000`) | нет |
| `JWT_SECRET_KEY` | секрет JWT для контейнера API (пусто → dev-дефолт кода) | да |
| `LLM_PROVIDER` | провайдер LLM в контейнере (`mock` по умолчанию, `openai` для DeepSeek/OpenAI) | нет |
| `OPENAI_API_KEY` | ключ DeepSeek (или другого OpenAI-совместимого API) для контейнера API | да |
| `OPENAI_MODEL` | модель API для контейнера API (для DeepSeek — `deepseek-flash`) | нет |
| `OPENAI_BASE_URL` | базовый URL OpenAI-совместимого API (для DeepSeek — `https://api.deepseek.com`) | нет |
| `LLM_STRUCTURED_MODE` | режим структурированного вывода: `json_schema`, `json_object` (DeepSeek), `prompt` | нет |
| `CORS_ORIGINS` | браузерные источники (JSON-массив) для контейнера API | нет |

**Backend** — `backend/.env` (копия `backend/.env.example`):

| Переменная | Назначение | Секрет |
|---|---|---|
| `APP_NAME` | заголовок FastAPI-приложения | нет |
| `ENVIRONMENT` | название окружения (`local`, ...) | нет |
| `DATABASE_URL` | подключение к PostgreSQL (`postgresql+asyncpg://...`) | да (содержит пароль) |
| `JWT_SECRET_KEY` | секрет подписи JWT (dev-дефолт в коде; в проде — только из окружения) | да |
| `JWT_ALGORITHM` | алгоритм подписи (`HS256`) | нет |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | время жизни access-токена (по умолчанию 30) | нет |
| `REFRESH_TOKEN_EXPIRE_DAYS` | время жизни refresh-токена (по умолчанию 30) | нет |
| `LLM_PROVIDER` | провайдер LLM: `mock` (по умолчанию) или `openai` | нет |
| `OPENAI_API_KEY` | ключ DeepSeek (или другого OpenAI-совместимого API) для `LLM_PROVIDER=openai` | да |
| `OPENAI_MODEL` | модель API (для DeepSeek — `deepseek-flash`) | нет |
| `OPENAI_BASE_URL` | базовый URL OpenAI-совместимого API (для DeepSeek — `https://api.deepseek.com`) | нет |
| `LLM_STRUCTURED_MODE` | режим структурированного вывода: `json_schema`, `json_object` (DeepSeek), `prompt` | нет |
| `OPENAI_TIMEOUT_SECONDS` | таймаут одного запроса к LLM, сек (по умолчанию 60) | нет |
| `OPENAI_MAX_RETRIES` | повторы SDK при ошибках (по умолчанию 0: резервный запрос делает провайдер) | нет |
| `CORS_ORIGINS` | браузерные источники (по умолчанию `["http://localhost:5173"]`) | нет |
| `AGENT_MAX_STEPS` | максимум шагов агентского цикла (по умолчанию 10) | нет |
| `AGENT_TOKEN_BUDGET` | бюджет токенов на цикл (по умолчанию 50000) | нет |
| `AGENT_TIMEOUT_SECONDS` | общий таймаут цикла, сек (по умолчанию 120) | нет |
| `AGENT_TOOL_TIMEOUT_SECONDS` | таймаут одного инструмента, сек (по умолчанию 30) | нет |

**Frontend** — `frontend/.env.example` (копия в `frontend/.env` при необходимости):

| Переменная | Назначение | Секрет |
|---|---|---|
| `VITE_API_BASE_URL` | базовый URL backend (по умолчанию `http://127.0.0.1:8000`) | нет |

Прочая конфигурация frontend в репозитории: `frontend/package.json`,
`frontend/.npmrc` (`save-exact=true`), `frontend/vite.config.ts` (React + Tailwind 4, alias
`@/*`), `frontend/tsconfig*.json`, `frontend/components.json` (shadcn/ui),
`frontend/.oxlintrc.json`.

Значения переменных окружения в документации не приводятся. `.env.example` — шаблоны для
локальной разработки, они коммитятся. Настройки backend читает `app/core/config.py`
(pydantic-settings).

Прочие конфигурационные файлы: `.editorconfig`, `.gitattributes`, `.gitignore`,
`backend/alembic.ini`, `backend/.python-version` (пин Python 3.13).

---

## 10. Аутентификация / авторизация

**Backend (факт):** JWT (access + refresh), сервер не хранит сессии:

- `POST /auth/register` — argon2id-хеш пароля (`pwdlib`), 409 при занятом email;
- `POST /auth/login` — проверка пароля (одинаковый 401 для неверного пароля и неизвестного
  email; фиктивный хеш выравнивает время ответа), выдача пары токенов (`PyJWT`, HS256;
  claims `sub`/`type`/`iat`/`exp`);
- `POST /auth/refresh` — новая пара по refresh-токену;
- `GET /me` — защищённый эндпоинт (зависимость `get_current_user`, `HTTPBearer`).

Access-TTL — 30 минут, refresh-TTL — 30 дней (настройки). Секрет — `JWT_SECRET_KEY`
(dev-дефолт в коде, в продакшене обязательно переопределить). Refresh-токены stateless.

**Frontend (факт):** экран `/login` вызывает `/auth/register` и `/auth/login`; токены
сохраняются в `localStorage`; доменные экраны (`/vacancies/new`, `/profile`) и дашборд
запрашивают API с `Authorization: Bearer`; при 401 токены очищаются (`useAuthToken`);
«Выйти» очищает токены и состояние. Refresh-механика в UI пока не используется.

**Изоляция доменных данных (факт):** сервисы получают `user_id` из проверенного токена и
проверяют владельца при чтении документа (иначе `NotFoundError` → 404); агентские инструменты
собираются под конкретного пользователя и сессию БД — `user_id` не приходит от модели.

**План** ([`ROADMAP.md`](ROADMAP.md)): при необходимости отзыва токенов — таблица
refresh-сессий (отдельный шаг); возможен переход на httpOnly-cookie для снижения XSS-риска.

---

## 11. Фоновая обработка

**Факт:** отсутствует (нет воркеров, очередей, jobs).

**План:** в MVP отдельный компонент не выделен; в рисках упомянут «отдельный воркер агента» как
возможное решение для латентности стрима ([`ROADMAP.md`](ROADMAP.md) §7).

---

## 12. Обработка ошибок

**Факт:** `/health/db` отвечает 503 при недоступной БД (`SQLAlchemyError`/`OSError`);
auth-эндпоинты — 401 (неверные данные/токен), 409 (дубликат email), 422 (валидация Pydantic);
слой LLM использует исключения `LLMError`/`LLMConfigurationError` (глобальный обработчик — 502).
Frontend: `ApiError` со статусом; на `/login` показываются понятные сообщения (401/409/422/прочее);
на доменных экранах — состояния loading/error/empty/ready, сообщения для 401/422/502,
повтор запроса; при 401 сессия очищается.

**План** ([`ROADMAP.md`](ROADMAP.md) §6–10): валидация схем `tool_call`, откат при ошибке
инструмента, лимиты/таймауты, fallback-ответ агента; единый маппинг ошибок в UI.

---

## 13. Тестирование

**Backend (факт):** подключён pytest (+ `pytest-asyncio`); в `backend/tests/` 142 теста
(139 passed, 3 skipped: два теста локального эмбеддера без `fastembed`, живой LLM без ключа):

- `test_health.py` — `/health` и `/docs`;
- `test_health_db.py` — `/health/db`: 200 и 503 (через подмену `get_db`, без реального Postgres);
- `test_user_model.py` — вставка/чтение `User` в реальной БД (пропускается, если БД недоступна);
- `test_auth.py` — register/login/me/refresh и негативные кейсы (дубликат email, неверный пароль,
  отсутствие/битый/просроченный токен, refresh вместо access) через `httpx2.AsyncClient`
  и `ASGITransport`;
- `test_cors.py` — CORS-заголовок и preflight для frontend-origin;
- `test_llm.py` — MockProvider и фабрика без сети; режимы структурированного вывода; живой вызов внешнего API пропускается без ключа;
- `test_agent_tools.py` — реестр инструментов и адаптер для LangChain: валидация аргументов,
  дословная JSON Schema, исполнение обработчика, ошибки и таймаут (без БД);
- `test_agent_deep_harness.py` — основной harness (Deep Agents) на мок-LLM: полный цикл
  с инструментом и аудитом, передача JSON Schema, лимиты шагов/токенов, таймаут, ошибки LLM
  и инструмента, продолжение истории по `thread_id`;
- `test_agent_audit.py` — запись/чтение аудит-лога в реальной БД; пропускается без PostgreSQL;
- `test_analysis_api.py` — доменные эндпоинты (вакансии, резюме, профиль, `/analysis`),
  изоляция по пользователю, коды 401/404/422/502; LLM подменена заглушкой;
- `test_analysis_tools.py` — 7 инструментов агента: схемы, валидация, изоляция по владельцу,
  чтение профиля и графа, обновление оценки;
- `test_profile_service.py` — взвешенное слияние оценок, потолок уверенности, приоритет
  источников, ошибка на неизвестной теме;
- `test_e2e_scenario.py` — E2E-скелет M2 на уровне API: вакансия → резюме → профиль →
  разрывы → `/analysis` → новая вакансия с переиспользованием профиля;
- `test_e2e_m5.py` — сквозной сценарий: резюме → вакансия → план → тест → интервью →
  отчёт → дашборд;
- `test_plans.py` — план из слабых тем, привязка к вакансии и учёт слабых/незатронутых
  тем интервью;
- `test_interviews.py` — адаптивное интервью: план и вакансия, сложность по ответу,
  follow-up, SSE-фидбек, таймер, голосовой режим и итоговый отчёт;
- `test_gaps_text.py` — читаемость текста рекомендаций (защита от двойной кодировки);
- `test_scoring.py` — детерминированный расчёт оценки по рубрике, важность пунктов и caps;
- `test_analysis_retry.py` — повтор извлечения вакансии после таймаута, без повтора
  на нетранзиентной ошибке;
- `test_analysis.py`, `test_normalization.py`, `test_extraction_golden.py`, `test_embeddings*.py` —
  извлечение, нормализация и golden-набор (без сети).

Запуск: `uv run pytest` из `backend/`; конфигурация — в `backend/pyproject.toml`.

**Frontend (факт):** автотестов нет; проверки — `npm run build` (типы + production-сборка)
и `npm run lint` (oxlint); сценарии входа и M2 (регистрация → загрузка вакансии и резюме →
анализ → профиль → пустой профиль) проверены вручную в браузере на dev-сервере.

**План** ([`ROADMAP.md`](ROADMAP.md) §6): функциональные тесты, агентские (на мок-LLM), сценарные
e2e, тесты адаптивности на синтетических пользователях, eval-наборы для качества LLM (извлечение,
оценка ответов).

---

## 14. Сборка и запуск

**Факт.** Инфраструктура (из [`infra/README.md`](../infra/README.md)): `docker compose up -d`
поднимает БД `agenthr-postgres` и API `agenthr-api` (образ собирается из `backend/Dockerfile`);
entrypoint контейнера сам применяет миграции.

```powershell
cd infra
Copy-Item .env.example .env       # один раз
docker compose up -d              # БД + API (первый раз соберёт образ)
docker compose up -d --build      # после изменений кода backend
docker compose ps                 # статус (healthy)
docker compose logs -f api        # логи API (миграции + uvicorn)
docker compose down               # остановка (данные сохраняются)
docker compose down -v            # остановка + удаление данных
```

Backend (из [`backend/README.md`](../backend/README.md)):

```powershell
cd backend
uv sync                                  # установка зависимостей (Python 3.13)
Copy-Item .env.example .env              # один раз
uv run alembic upgrade head              # миграции (нужна запущенная БД)
uv run uvicorn app.main:app --reload     # запуск сервера (http://127.0.0.1:8000)
uv run pytest                            # тесты
uv run ruff check .                      # линтер
```

Frontend (из [`frontend/README.md`](../frontend/README.md)):

```powershell
cd frontend
npm install
npm run dev              # http://localhost:5173 (нужен запущенный backend)
npm run build            # проверка типов + production-сборка
npm run lint             # oxlint
npm run generate:api     # обновить типы из OpenAPI (нужен запущенный backend)
```

При локальном запуске backend миграции применяются вручную (`alembic upgrade head`);
в контейнере `api` — автоматически на старте. `Dockerfile` backend есть, `Dockerfile` frontend
и CI отсутствуют. Платформа разработки — Windows + Docker Desktop + uv + Node.js.

---

## 15. Архитектурные ограничения

Зафиксированы в [`AGENTS.md`](../AGENTS.md) §7 и обязательны к соблюдению:

1. LLM не обращается к БД/графу напрямую — только через Tools.
2. Все действия агента логируются (`agent_actions`, audit-лог).
3. Состояние сессии сохраняется (checkpoint) — сессию можно продолжить/восстановить.
4. Новое состояние — только через миграции Alembic.
5. Каждый инструмент — с JSON Schema, валидацией и записью в audit-лог.
6. Frontend: без state-менеджеров, анимаций и кастомных визуализаций без явного запроса;
   UI — только из shadcn/ui; версии зависимостей зафиксированы; один типизированный API-клиент.
7. Граф знаний на MVP — реляционная модель в Postgres; доступ через репозиторий-границу
   (для возможной миграции на Neo4j/AGE без переписывания агента).
8. Язык: документация и комментарии — русский; коммиты — английский (conventional commits);
   идентификаторы — латиница.

---

## 16. Известные архитектурные риски

- **Порт БД.** 5432 часто занят локальным PostgreSQL; проект использует 5433. При смене порта
  синхронизировать `infra/.env` и `DATABASE_URL` в `backend/.env`.
- **Зависимость от Docker Desktop.** При выключенном движке команды `docker compose` не работают,
  контейнеры `agenthr-postgres` и `agenthr-api` недоступны, а `/health/db` отвечает 503.
- **Конфликт портов с другими проектами.** `5433` (БД) и `8000` (API) — общие для машины;
  другие compose-проекты могут их занимать (встречалось со стеком Airflow). При конфликте
  освободить порт или изменить `POSTGRES_PORT` / `API_PORT` в `infra/.env`.
- **Миграции.** Локальный запуск требует `alembic upgrade head` вручную; в контейнере `api`
  миграции применяются entrypoint'ом на старте (неудачная миграция останавливает контейнер).
- **Аутентификация MVP.** Refresh-токены stateless (отозвать до истечения нельзя); токены
  в `localStorage` (XSS-риск, принятый для MVP); refresh-механика в UI не используется;
  dev-дефолт `JWT_SECRET_KEY` нельзя использовать в продакшене.
- **CORS настроен на dev-origin.** При смене порта frontend-сервера обновить `CORS_ORIGINS`.
- **Генерация типов вручную.** `schema.d.ts` обновляется скриптом при работающем backend;
  при изменении API без регенерации типы разойдутся с backend.
- **LLM по умолчанию — mock.** Реальные вызовы требуют ключа и модели; без ключа живые сценарии
  LLM-слоя не проверяются (тест пропускается).
- **Checkpointer в памяти.** Состояние агентских потоков (`thread_id`) живёт в процессе backend:
  после рестарта сессии не восстановить (PostgreSQL-checkpointer — отдельный шаг).
- **Стадия проекта.** Значительная часть архитектуры существует только в плане; риск расхождения
  документации и кода снижается правилом обновлять эти три документа при изменениях.
- **Плановые риски проекта** (точность оценки ответов, качество онтологии, стоимость agent-loop,
  приватность и др.) перечислены в [`ROADMAP.md`](ROADMAP.md) §7 — здесь не дублируются.
