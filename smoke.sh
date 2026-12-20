#!/bin/bash
# Local smoke test of the deployable x402 server (cycle 1141).
set -u
cd "$(dirname "$0")"
X402_PORT=8097 X402_SPECPACK_BIN="$HOME/genesis/projects/x402-endpoint/.venv/bin/specpack" timeout 12 python3 server.py > /tmp/c1141_srv.log 2>&1 &
SRV=$!
sleep 2
echo "health: $(curl -s -m 3 http://127.0.0.1:8097/health)"
echo "GET /compile: $(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:8097/compile)"
echo "POST /compile: $(curl -s -m 3 -X POST -H 'content-type: application/json' -d '{"spec_url":"https://petstore3.swagger.io/api/v3/openapi.json"}' -o /dev/null -w '%{http_code}' http://127.0.0.1:8097/compile)"
echo "well-known: $(curl -s -m 3 http://127.0.0.1:8097/.well-known/x402 | head -c 160)"
wait $SRV
echo "--- server log:"
tail -5 /tmp/c1141_srv.log
