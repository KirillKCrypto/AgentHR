#!/bin/sh
# Entrypoint backend-контейнера: применяет миграции и запускает uvicorn (без dev-reload).
# Флаги RUN_MIGRATIONS_ON_START и RUN_ONTOLOGY_SEED позволяют отключить шаги
# на платформах с холодным стартом, где миграции уже применены.
set -e

if [ "${RUN_MIGRATIONS_ON_START:-true}" = "true" ]; then
    echo "[entrypoint] Применяю миграции Alembic (alembic upgrade head)..."
    alembic upgrade head
else
    echo "[entrypoint] Миграции пропущены (RUN_MIGRATIONS_ON_START=false)"
fi

# Идемпотентный сид: без него в свежей БД нет canonical-тем, и авто-ревью
# не с чем сравнивать новые навыки.
if [ "${RUN_ONTOLOGY_SEED:-true}" = "true" ]; then
    echo "[entrypoint] Синхронизирую онтологию (python -m app.ontology.seed)..."
    python -m app.ontology.seed
else
    echo "[entrypoint] Сид онтологии пропущен (RUN_ONTOLOGY_SEED=false)"
fi

# Render, Cloud Run и другие платформы передают порт через PORT.
PORT="${PORT:-8000}"
echo "[entrypoint] Запускаю uvicorn на 0.0.0.0:${PORT}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}" --workers "${UVICORN_WORKERS:-1}"
