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
fi
backend/.venv/bin/pip install -q --upgrade pip -r backend/requirements.txt

echo "[SETUP] Собираю актуальный фронтенд (/table и /play)..."
if [ ! -d "frontend/node_modules" ]; then
  (cd frontend && npm install)
fi
(cd frontend && npm run build)

# По умолчанию запускаем на http://localhost:8000/table без предупреждения самоподписанного SSL.
# Для подключения телефонов с микрофоном по домашнему Wi-Fi передайте флаг --https (порт 8443).
if [[ "${1:-}" == "--https" ]]; then
  export USE_HTTPS=true
  export PORT="${PORT:-8443}"
  OPEN_URL="https://localhost:${PORT}/table"
else
  export USE_HTTPS="${USE_HTTPS_OVERRIDE:-false}"
  export PORT="${PORT_OVERRIDE:-8000}"
  OPEN_URL="http://localhost:${PORT}/table"
fi

echo ""
echo "👉 Откройте экран стола в браузере: ${OPEN_URL}"
echo ""

(
  sleep 1.8
  if command -v open >/dev/null 2>&1; then
    open "${OPEN_URL}" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "${OPEN_URL}" >/dev/null 2>&1 || true
  fi
) &

PYTHONPATH="$ROOT_DIR/backend" backend/.venv/bin/python backend/run_server.py
