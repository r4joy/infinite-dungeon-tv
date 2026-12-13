#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[INFO] Создан .env из .env.example — впишите туда ваш GEMINI_API_KEY (или играйте в Демо-режиме ПЧК)."
fi

if [ ! -d "backend/.venv" ]; then
  echo "[SETUP] Создаю Python окружение..."
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install --upgrade pip -r backend/requirements.txt
fi

if [ ! -d "frontend/dist" ]; then
  echo "[SETUP] Собираю фронтенд (/table и /play)..."
  (cd frontend && npm install && npm run build)
fi

PYTHONPATH="$ROOT_DIR/backend" backend/.venv/bin/python backend/run_server.py
