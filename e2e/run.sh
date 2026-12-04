#!/usr/bin/env bash
# Browser regression checks against the built frontend (frontend/out) and the backend in replay mode.
# Needs: backend deps installed, `npm run build` done in frontend, `npm ci && npx playwright install chromium` here.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$HERE/.."; TMP="$(mktemp -d)"
for port in 4321 8000; do   # an old server on these ports would answer instead of the ones started here
  if curl -s -o /dev/null --max-time 2 "http://localhost:$port/"; then echo "Port $port is already in use. Stop that server first."; exit 1; fi
done
python3 - "$ROOT/backend/tests/fixtures/bst-replay.json" "$TMP/short.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))["responses"][:4]          # plan + 2 steps, then the model "fails"
json.dump({"responses": r}, open(sys.argv[2], "w"))
PY
python3 -m http.server 4321 --directory "$ROOT/frontend/out" >"$TMP/web.log" 2>&1 & WEB_PID=$!
API_PID=""
api() {   # api <replay file> <delay>
  [ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null && wait "$API_PID" 2>/dev/null || true
  rm -rf "$TMP/data"
  (cd "$ROOT/backend" && BROFESSOR_TTS=off BROFESSOR_PROVIDER=replay BROFESSOR_REPLAY="$1" BROFESSOR_REPLAY_DELAY="$2" \
     BROFESSOR_DATA="$TMP/data" BROFESSOR_CORS=http://localhost:4321 exec python3 -m uvicorn app.main:app --port 8000 >"$TMP/api.log" 2>&1) &
  API_PID=$!
  for _ in $(seq 40); do curl -sf localhost:8000/api/health >/dev/null && return; sleep 0.25; done
  echo "API did not start"; cat "$TMP/api.log"; exit 1
}
trap 'kill $WEB_PID ${API_PID:-} 2>/dev/null || true' EXIT
FIX="$ROOT/backend/tests/fixtures"
api "$TMP/short.json" 0.3;          node "$HERE/harden.js" stopped
api "$FIX/bst-replay.json" 0.05;    node "$HERE/harden.js" cached
api "$FIX/doubt-replay.json" 2;     node "$HERE/harden.js" stale
api "$FIX/doubt-replay.json" 0.8;   node "$HERE/harden.js" doubt
node "$HERE/harden.js" point
echo "All browser checks passed."
