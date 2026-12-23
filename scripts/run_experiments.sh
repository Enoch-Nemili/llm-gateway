#!/usr/bin/env bash
# Runs every measurement in the README against local Ollama models and writes
# loadtest/RESULTS.md. Requests run one at a time (CONCURRENCY=1) so the comparison
# measures routing and caching, not a laptop GPU queueing four 7B generations.
# Takes roughly 30-60 minutes on a laptop.
#   bash scripts/run_experiments.sh
set -euo pipefail
cd "$(dirname "$0")/.."
PORT=8080
CONCURRENCY="${CONCURRENCY:-1}"
URL="http://127.0.0.1:$PORT"
OUT=loadtest/results
GW=""
mkdir -p "$OUT"

for m in llama3.2:3b qwen2.5:7b nomic-embed-text; do
  ollama list | grep "^$m" >/dev/null || { echo "Missing model $m: run 'ollama pull $m'"; exit 1; }
done

start_gateway() {
  llm-gateway serve --config "$1" --port $PORT > "$OUT/gateway.log" 2>&1 &
  GW=$!
  for _ in $(seq 1 30); do curl -sf "$URL/healthz" >/dev/null && return; sleep 1; done
  echo "gateway did not start"; cat "$OUT/gateway.log"; exit 1
}
stop_gateway() { [ -n "$GW" ] || return 0; kill "$GW" 2>/dev/null || true; wait "$GW" 2>/dev/null || true; GW=""; }
trap stop_gateway EXIT

echo "== 1/5 Cache similarity sweep (embedding model only)"
llm-gateway cache-sweep --out "$OUT/cache-sweep.json" | tee "$OUT/cache-sweep.md"

# Warm both models so the first run doesn't pay the model-loading time.
start_gateway loadtest/configs/no-cache.yaml
for m in small large; do
  curl -s "$URL/v1/chat/completions" -H "Authorization: Bearer team-search-key" \
    -d "{\"model\":\"$m\",\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}]}" >/dev/null
done

echo "== 2/5 Baseline: every request on the large model, no cache"
llm-gateway loadtest --url "$URL" --label all-large --model large --concurrency "$CONCURRENCY" --out "$OUT"
echo "== 3/5 Routing, no cache"
llm-gateway loadtest --url "$URL" --label routing --model auto --concurrency "$CONCURRENCY" --out "$OUT"
stop_gateway

echo "== 4/5 Routing + semantic cache"
start_gateway loadtest/configs/with-cache.yaml
llm-gateway loadtest --url "$URL" --label routing+cache --model auto --concurrency "$CONCURRENCY" --out "$OUT"

echo "== 5/5 Rate limit: 40 rapid requests on a key allowed 30 per minute"
python3 - "$URL" > "$OUT/rate-limit.json" <<'PY'
import json, sys, httpx
url = sys.argv[1]
codes = []
with httpx.Client(timeout=120) as c:
    for _ in range(40):
        r = c.post(f"{url}/v1/chat/completions", headers={"Authorization": "Bearer team-support-key"},
                   json={"model": "small", "temperature": 0, "messages": [{"role": "user", "content": "Say OK."}]})
        codes.append(r.status_code)
print(json.dumps({"sent": 40, "ok": codes.count(200), "limited_429": codes.count(429), "codes": codes}))
PY
cat "$OUT/rate-limit.json"
stop_gateway

llm-gateway report "$OUT/all-large.json" "$OUT/routing.json" "$OUT/routing-cache.json" > loadtest/RESULTS.md
echo; cat loadtest/RESULTS.md
echo; echo "Done. Results in loadtest/RESULTS.md and $OUT/"
