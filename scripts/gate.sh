#!/usr/bin/env bash
# Gate G1 (plan Task 6): a fresh build with NO keys must
#   1. build in <= 10 minutes,
#   2. answer /api/health with 200 and mode "sample",
#   3. serve the home page with the data-app="masterji" marker,
#   4. pass `pytest -m gate` inside the image.
# Keys are stripped on purpose: a local .env or exported key can't turn the gate into live mode.
# Owner: Aryaman. Usage: bash scripts/gate.sh   (GATE_PORT=3100 to use another port)
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${GATE_PORT:-3000}"
export COMPOSE_PROJECT_NAME=masterji-gate PORT
KEYLESS=(env -u SARVAM_API_KEY -u DEEPGRAM_API_KEY -u LLM_API_KEY -u LLM_PROVIDER -u LLM_MODEL)
compose() { "${KEYLESS[@]}" docker compose --env-file /dev/null "$@"; }
cleanup() { compose down -v --remove-orphans >/dev/null 2>&1 || true; }
trap cleanup EXIT

fail() { echo "GATE FAIL: $*" >&2; exit 1; }

echo "== 1/4 build (limit 600 s)"
t0=$(date +%s)
compose build --pull
"${KEYLESS[@]}" docker build --target test -t masterji-gate-test . >/dev/null
secs=$(( $(date +%s) - t0 ))
echo "build took ${secs} s"
[ "$secs" -le 600 ] || fail "build took ${secs} s (> 600 s)"

echo "== 2/4 health"
compose up -d
health=""
for _ in $(seq 1 60); do
  health=$(curl -fsS "http://localhost:${PORT}/api/health" 2>/dev/null) && break
  sleep 1
done
[ -n "$health" ] || { compose logs --tail 50; fail "no /api/health answer on port ${PORT}"; }
echo "$health"
echo "$health" | grep -q '"mode":"sample"' || fail "mode is not sample: $health"

echo "== 3/4 home page marker"
curl -fsS "http://localhost:${PORT}/" | grep -q 'data-app="masterji"' || fail "home page has no data-app marker"

echo "== 4/4 pytest -m gate in the image"
"${KEYLESS[@]}" docker run --rm masterji-gate-test || fail "gate tests failed"

echo "GATE PASS (build ${secs} s)"
