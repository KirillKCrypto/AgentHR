# Infra

Инфраструктура локальной разработки: Docker Compose с сервисами API, PostgreSQL и
опциональным STT для голосового ввода.

| Сервис | Контейнер | Что это | Порт на хосте |
|---|---|---|---|
| `postgres` | `agenthr-postgres` | PostgreSQL 16 + pgvector | `POSTGRES_PORT` (по умолчанию `5433`) |
| `api` | `agenthr-api` | backend-приложение (образ из `backend/Dockerfile`) | `API_PORT` (по умолчанию `8000`) |
| `stt` | `agenthr-stt` | GigaAM, профиль `voice` | `STT_PORT` (по умолчанию `9000`) |

## Запуск

```powershell
cd infra
Copy-Item .env.example .env   # один раз, локальные значения не коммитятся
docker compose up -d          # первый раз соберёт образ API
```

Проверка: `docker compose ps` — оба контейнера должны быть `healthy`.

API доступен на `http://127.0.0.1:8000` (+ `/docs`). Контейнер `api` при старте сам применяет
миграции Alembic, поэтому отдельно запускать `alembic upgrade head` для контейнерной БД не нужно.

## Изменения кода backend

Код копируется в образ (монтирования нет) — после правок нужна пересборка:

```powershell
docker compose up -d --build
docker compose logs -f api     # логи: миграции + uvicorn
```

## Голосовой ввод (STT)

```powershell
# в infra/.env: STT_BASE_URL=http://stt:9000
docker compose --profile voice up -d --build
```

Первый запуск скачивает torch и модель GigaAM в volume `stt_models`; образ использует
CPU-сборку torch без CUDA. Аудио не сохраняется. Без профиля `voice` голосовой ввод
отключён, текстовый работает.

## Production на VPS

Отдельный стек без локального PostgreSQL: БД остаётся в Neon, Caddy раздаёт
frontend и проксирует `/api` в FastAPI.

```powershell
cd infra
$env:DOMAIN = "agenthr.example.com"
docker compose -f docker-compose.prod.yml up -d --build
```

- `docker-compose.prod.yml` — api + Caddy, без postgres;
- `Caddyfile` — same-origin `/api`, TLS и SPA-fallback;
- frontend собирается из `frontend/Dockerfile` с `VITE_API_BASE_URL=/api`;
- миграции и сид онтологии выполняются entrypoint, флаги
  `RUN_MIGRATIONS_ON_START` и `RUN_ONTOLOGY_SEED` берутся из `.env`.

Подробный порядок деплоя и переезда — в [`docs/DEPLOYMENT.md`](../docs/DEPLOYMENT.md).

## Подключение к БД
- Хост `localhost`, порт из `POSTGRES_PORT` в `.env` (по умолчанию `5433` — 5432 часто занят локальным PostgreSQL)
- Пользователь / пароль / база — из `.env` (по умолчанию `agenthr` / `agenthr` / `agenthr`)
- Внутри compose-сети контейнер `api` подключается к БД по `postgres:5432`

```powershell
docker compose exec postgres psql -U agenthr -d agenthr -c "SELECT version();"
docker compose exec postgres psql -U agenthr -d agenthr -c "SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';"
docker compose exec postgres psql -U agenthr -d agenthr -c "\dt"
```

## Настройки API

Передаются в контейнер `api` из `infra/.env` (шаблон — `.env.example`): `API_PORT`,
`JWT_SECRET_KEY`, `LLM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL`,
`LLM_STRUCTURED_MODE`, `CORS_ORIGINS`. По умолчанию `LLM_PROVIDER=mock` — сеть не нужна.
Основной провайдер — DeepSeek: `LLM_PROVIDER=openai`, `OPENAI_BASE_URL=https://api.deepseek.com`,
`OPENAI_MODEL=deepseek-flash`, `LLM_STRUCTURED_MODE=json_object`.

## Остановка

```powershell
docker compose down      # остановить, данные сохраняются в volume
docker compose down -v   # остановить и удалить все данные
```

## Возможные проблемы

- `Bind for 0.0.0.0:5433 failed: port is already allocated` — порт `5433` или `8000` занят
  другим проектом (другой compose-стек, локальный PostgreSQL). Освободите порт или измените
  `POSTGRES_PORT` / `API_PORT` в `.env` и перезапустите.
- Контейнер `api` перезапускается по кругу — смотрите `docker compose logs api`: обычно это
  неудачная миграция или недоступная БД.
- Изменения кода не видны — образ не пересобран: `docker compose up -d --build`.
