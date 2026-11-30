#!/usr/bin/env bash
# mcp-live.sh — the MCP server against the compose API (BUG-037). Run from anywhere, with the
# compose stack up:
#
#   scripts/mcp-live.sh [pytest args …]
#
# 1. makes a throwaway user with an API key in the compose database;
# 2. builds mcp/'s test image and runs tests/test_live_api.py in it on the compose network,
#    driving the real server over stdio with a real MCP client;
# 3. builds mcp/'s runtime image, starts it with --http on the compose network, and runs the
#    same tests through it over streamable HTTP. The container is removed afterwards.
#
# The user is left behind, as the other gates leave theirs (email mcp-live-*@scrapeflow.test).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"

KEY="$(cd "$REPO/docker" && docker compose exec -T api /app/.venv/bin/python - <<'EOF' 2>/dev/null | tail -1
import asyncio, logging, uuid
logging.disable(logging.CRITICAL)
from app.auth.api_key import generate_api_key, hash_api_key
from app.core.db import AsyncSessionLocal, engine
from app.models.api_key import ApiKey
from app.models.user import User
engine.echo = False

async def main():
    raw = generate_api_key()
    async with AsyncSessionLocal() as db:
        tag = uuid.uuid4().hex
        user = User(clerk_id=f"mcp_live_{tag}", email=f"mcp-live-{tag[:8]}@scrapeflow.test")
        db.add(user)
        await db.flush()
        db.add(ApiKey(user_id=user.id, key_hash=hash_api_key(raw), name="mcp live"))
        await db.commit()
    print(raw)

asyncio.run(main())
EOF
)"
case "$KEY" in sf_*) ;; *) echo "could not make an API key" >&2; exit 1 ;; esac

docker build -q --target test -t scrapeflow-mcp-test "$REPO/mcp" >/dev/null
docker build -q -t scrapeflow-mcp "$REPO/mcp" >/dev/null
LIVE=(docker run --rm --network docker_default -e MCP_LIVE_API_URL=http://api:8000
      -e MCP_LIVE_API_KEY="$KEY" scrapeflow-mcp-test python -m pytest tests/test_live_api.py -q
      -p no:cacheprovider)

echo "== stdio"
"${LIVE[@]}" "$@"

echo "== streamable HTTP"
HOSTED=mcp-live-http
trap 'docker rm -f "$HOSTED" >/dev/null 2>&1' EXIT
docker run -d --rm --name "$HOSTED" --network docker_default \
    -e SCRAPEFLOW_API_URL=http://api:8000 scrapeflow-mcp python server.py --http >/dev/null
for _ in $(seq 50); do
    docker run --rm --network docker_default scrapeflow-mcp-test \
        python -c "import httpx; httpx.get('http://$HOSTED:8080/healthz').raise_for_status()" \
        >/dev/null 2>&1 && break
    sleep 0.2
done
"${LIVE[@]:0:3}" -e MCP_LIVE_HTTP_URL="http://$HOSTED:8080" "${LIVE[@]:3}" "$@"
