#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATABASE="agenthr_test"
DATABASE_URL="postgresql+asyncpg://agenthr:agenthr@localhost:5433/agenthr_test"

if ! docker info >/dev/null 2>&1; then
  echo "Docker не запущен."
  exit 1
fi

EXISTS="$(docker exec agenthr-postgres psql -U agenthr -d postgres -tAc \
  "SELECT 1 FROM pg_database WHERE datname='${DATABASE}'" | tr -d '[:space:]')"
if [ "${EXISTS}" != "1" ]; then
  docker exec agenthr-postgres psql -U agenthr -d postgres \
    -c "CREATE DATABASE ${DATABASE};" >/dev/null
fi

cd "${ROOT}/backend"
export DATABASE_URL
uv run alembic upgrade head
uv run pytest "$@"
