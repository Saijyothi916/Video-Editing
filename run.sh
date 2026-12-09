#!/usr/bin/env bash
# Start Reel Studio: API + built UI on http://localhost:8000
#   STUDIO_WHISPER_MODEL=medium ./run.sh   (better Telugu; default "small")
#   ANTHROPIC_API_KEY=...       ./run.sh   (assistant plans with Claude; otherwise offline planner)
#   ./run.sh --dev                         (API with reload + Vite dev server on :5173)
set -euo pipefail
cd "$(dirname "$0")"
if [[ "${1:-}" == "--dev" ]]; then
  (cd backend && python3 -m uvicorn app.main:app --reload --port 8000) &
  trap 'kill %1' EXIT
  cd frontend && npm run dev
else
  [[ -f frontend/dist/index.html ]] || (cd frontend && npm install --no-audit --no-fund && npm run build)
  cd backend && exec python3 -m uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}"
fi
