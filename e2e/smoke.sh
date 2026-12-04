#!/usr/bin/env bash
# Smoke check a deployment:  bash e2e/smoke.sh https://brofessor.onrender.com https://brofessor-api.onrender.com
# Free hosts sleep when idle: the first request can take ~1 minute while the API wakes up.
set -uo pipefail
WEB="${1%/}"; API="${2%/}"; fails=0
ok()   { echo "  ok    $1"; }
bad()  { echo "  FAIL  $1"; fails=$((fails+1)); }
echo "API $API"
h=$(curl -s --max-time 90 "$API/api/health") && echo "$h" | grep -q '"ok":true' && ok "health: $h" || bad "health"
echo "$h" | grep -q '"samples":true' && ok "API can read the sample lessons" || bad "API cannot read frontend/public/lessons (deployed with the wrong root?)"
echo "$h" | grep -q '"uploads":false' && ok "uploads are off (public deployment)" || bad "uploads should be off on a public deployment"
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -F "file=@README.md" "$API/api/materials"); [ "$code" = 403 ] && ok "upload refused (403)" || bad "upload returned $code"
acao=$(curl -s -D - -o /dev/null -H "Origin: $WEB" "$API/api/health" | tr -d '\r' | grep -i '^access-control-allow-origin' || true)
[ -n "$acao" ] && ok "CORS allows the site ($acao)" || bad "CORS does not allow $WEB"
echo "Site $WEB"
for path in / /lesson/?id=bst-insertion /lessons/bst-insertion.json /lessons/index.json; do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$WEB$path"); [ "$code" = 200 ] && ok "GET $path" || bad "GET $path -> $code"
done
hdr=$(curl -s -D - -o /dev/null "$WEB/" | tr -d '\r' | grep -ci '^x-content-type-options: nosniff'); [ "$hdr" -ge 1 ] && ok "security headers" || bad "missing security headers"
echo "Streaming (one real generation; uses a little of the API key's quota)"
first=$( { curl -s -N --max-time 120 "$API/api/generate?topic=Bubble%20sort&level=Quick%20revision&language=english" & } | grep -m1 -E '^event: (step|error)' )
case "$first" in "event: step") ok "SSE delivered the first step";; "event: error") bad "generation returned an error event";; *) bad "no step within 120 s";; esac
echo; [ $fails = 0 ] && echo "All smoke checks passed." || { echo "$fails check(s) failed."; exit 1; }
