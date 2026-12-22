#!/usr/bin/env bash
# One-shot dev launcher. Creates venv if missing, installs deps, starts server.
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d "backend/.venv" ]; then
  echo "→ Creating virtualenv…"
  python3 -m venv backend/.venv
fi

# shellcheck source=/dev/null
source backend/.venv/bin/activate

echo "→ Installing dependencies…"
pip install -q --upgrade pip
pip install -q -r backend/requirements.txt

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp .env.example .env
  echo "→ Created .env from .env.example"
fi

echo "→ Starting server at http://localhost:8000"
cd backend
exec uvicorn app.main:app --reload --port 8000
