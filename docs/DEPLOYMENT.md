# Деплой AgentHR

Схема для бесплатного стенда:

```text
Cloudflare Pages   React-статика
Render free        FastAPI в Docker
Modal              STT GigaAM
Neon               PostgreSQL + pgvector
```

Локальный Postgres в production не нужен: приложение и Alembic подключаются к Neon.

## 1. Neon

В Neon уже есть проект и ветка `production`. Нужны две строки:

- `DATABASE_URL` — pooled URL, его использует приложение;
- `DATABASE_URL_UNPOOLED` — прямой URL, его использует Alembic.

Обе строки хранятся только в переменных окружения платформ. В репозиторий они не попадают.

Проверка:

```powershell
cd backend
uv run alembic current
```

Ожидается `c8d9e0f1a2b3 (head)`.

## 2. STT на Modal

Установка CLI и вход:

```powershell
pip install modal
modal setup
```

Секрет создаётся до деплоя:

```powershell
modal secret create agenthr-stt STT_SHARED_SECRET=<длинный-случайный-секрет>
```

Деплой:

```powershell
modal deploy stt/modal_app.py
```

`modal deploy` печатает URL приложения. Сохраните его:

```text
STT_BASE_URL=https://<выданный-адрес>.modal.run
STT_SHARED_SECRET=<тот же секрет>
STT_TIMEOUT_SECONDS=300
```

Проверка:

```powershell
curl https://<выданный-адрес>.modal.run/health
```

Модель GigaAM скачивается один раз в Modal Volume `agenthr-stt-models`.
Первый запрос после простоя поднимает контейнер, это может занять минуты.

## 3. Backend на Render

В репозитории лежит `render.yaml`. Импорт:

1. Render Dashboard → New → Blueprint.
2. Выбрать репозиторий AgentHR.
3. Render создаст сервис `agenthr-api` по `render.yaml`.

### Через Dashboard без Blueprint

Если создавать Web Service вручную, выбрать **Public Git Repository** и указать:

| Поле | Значение |
|---|---|
| Repository URL | `https://github.com/KirillKCrypto/AgentHR` |
| Branch | `main` |
| Name | `agenthr-api` |
| Region | `Frankfurt` |
| Language | `Docker` |
| Root Directory | `backend` |
| Dockerfile Path | `Dockerfile` |
| Health Check Path | `/health` |
| Plan | `Free` |

`Root Directory` обязателен: Dockerfile лежит в `backend/`, и контекст сборки
тоже должен быть `backend/`. Без него Render ищет `pyproject.toml` в корне
репозитория и сборка падает.

Альтернатива: Root Directory оставить пустым, Dockerfile Path указать
`backend/Dockerfile`, Docker Build Context Directory — `backend`.

Переменные, которые нужно заполнить вручную:

| Переменная | Значение |
|---|---|
| `DATABASE_URL` | pooled URL Neon |
| `DATABASE_URL_UNPOOLED` | прямой URL Neon |
| `CORS_ORIGINS` | `["https://<frontend>.pages.dev"]` |
| `STT_BASE_URL` | URL Modal из шага 2 |
| `STT_SHARED_SECRET` | тот же секрет, что в Modal |

`JWT_SECRET_KEY` и `SETTINGS_ENCRYPTION_KEY` Render генерирует сам.

Первый деплой выполняет миграции и сид онтологии: в `render.yaml` включены
`RUN_MIGRATIONS_ON_START=true` и `RUN_ONTOLOGY_SEED=true`.

После успешного первого деплоя их можно выставить в `false`, чтобы не тратить
время на каждом холодном старте.

Проверка:

```powershell
Invoke-RestMethod https://<service>.onrender.com/health
Invoke-RestMethod https://<service>.onrender.com/health/db
```

Ожидается `{"status":"ok"}`.

Особенности free-тарифа:

- 0.1 CPU, 512 МБ RAM;
- сон через 15 минут без трафика, пробуждение около минуты;
- 750 часов в месяц;
- нет persistent disk, shell и масштабирования;
- Render может приостановить сервис при высоком объёме исходящих запросов.

## 4. Frontend на Cloudflare Pages

1. Pages → Create project → Connect to Git.
2. Root directory: `frontend`.
3. Build command: `npm ci && npm run build`.
4. Output directory: `dist`.
5. Environment variable:

```text
VITE_API_BASE_URL=https://<service>.onrender.com
```

`frontend/public/_redirects` уже содержит SPA fallback:

```text
/* /index.html 200
```

После публикации добавьте адрес Pages в `CORS_ORIGINS` backend:

```json
["https://<frontend>.pages.dev"]
```

И перезапустите Render-сервис.

## 5. Проверка сценария

1. Открыть frontend, зарегистрироваться.
2. Добавить LLM-ключ в настройках.
3. Загрузить резюме.
4. Создать вакансию.
5. Проверить план и тест по теме.
6. Начать интервью, отправить голосовой ответ.

Голосовой ответ проверяет всю цепочку: Pages → Render → Modal → Neon.

## 6. Переезд на VPS

Когда бесплатных лимитов станет мало:

1. Поднять VPS с Docker и доменом.
2. Заполнить `infra/.env` по `infra/.env.example`.
3. Указать `DOMAIN=agenthr.example.com`.
4. Запустить:

```powershell
cd infra
docker compose -f docker-compose.prod.yml up -d --build
```

Caddy сам получит TLS. Frontend собирается с `VITE_API_BASE_URL=/api`,
поэтому браузер ходит на тот же домен, а Caddy проксирует `/api` в FastAPI.

При переезде:

- данные в Neon не переносятся;
- достаточно переключить DNS на IP VPS;
- Render и Modal можно удалить после проверки;
- секреты остаются те же, поэтому сохранённые LLM-ключи расшифровываются.

Локальная проверка production-стека:

```powershell
cd infra
$env:DOMAIN = "localhost"
docker compose -f docker-compose.prod.yml up -d --build
```

## Переменные окружения

| Переменная | Где | Назначение |
|---|---|---|
| `DATABASE_URL` | Render, VPS | pooled Neon URL |
| `DATABASE_URL_UNPOOLED` | Render, VPS | прямой Neon URL для Alembic |
| `JWT_SECRET_KEY` | Render, VPS | подпись токенов |
| `SETTINGS_ENCRYPTION_KEY` | Render, VPS | шифрование ключей LLM |
| `CORS_ORIGINS` | Render, VPS | JSON-массив источников frontend |
| `STT_BASE_URL` | Render, VPS | адрес Modal или контейнера STT |
| `STT_SHARED_SECRET` | Render, VPS, Modal | общий секрет STT |
| `STT_TIMEOUT_SECONDS` | Render, VPS | 300 для холодных стартов |
| `VITE_API_BASE_URL` | Pages, VPS build | адрес API для frontend |

## Если деплой падает

### `sqlalchemy.exc.ArgumentError: Could not parse SQLAlchemy URL`

Причина: `DATABASE_URL` пустой или содержит лишние символы. Alembic не может
разобрать строку подключения.

Проверьте в Render → Environment:

- значение начинается с `postgresql://` или `postgres://`;
- нет кавычек вокруг строки;
- нет префикса `DATABASE_URL=` внутри значения;
- нет пробелов и переводов строк;
- вместо `<pooled Neon URL>` подставлена реальная строка из Neon.

Правильно:

```text
postgresql://user:password@host/db?sslmode=require
```

Неправильно:

```text
"DATABASE_URL=postgresql://user:password@host/db"
```

`DATABASE_URL_UNPOOLED` можно оставить пустым: приложение возьмёт основной URL.
После исправления нажмите Manual Deploy → Deploy latest commit.

## Безопасность

- `JWT_SECRET_KEY` и `SETTINGS_ENCRYPTION_KEY` должны быть длинными случайными.
- `SETTINGS_ENCRYPTION_KEY` нельзя менять после сохранения первых LLM-ключей:
  иначе они перестанут расшифровываться.
- Регистрация открыта всем. Для публичного демо это нормально; для закрытого
  стенда нужен отдельный механизм приглашений.
- STT без `STT_SHARED_SECRET` открыт всем. На публичном хостинге секрет обязателен.
- Серверный LLM-ключ не используется: каждый пользователь вводит свой.
