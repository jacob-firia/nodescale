#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# compose.yml, the gateway's services, with nothing but this repository.
#
#     bash deploy/tests/test_compose_base.sh             # config and the overlay guard
#     bash deploy/tests/test_compose_base.sh --self-test # plus planted host-only settings
#     bash deploy/tests/test_compose_base.sh --boot      # plus a run on this Docker (built images)
#
# 1. `docker compose config` of compose.yml with .env.example alone, and with tls/compose.tls.yml.
# 2. The overlay guard: compose.yml with tests/compose.mac-test.yml has no host networking, no
#    journald logging, no bind of a host path outside the project (the Docker socket aside) and
#    no volume driver_opts, so the overlay accounts for every host-only setting compose.yml has.
#    --self-test plants one of each in a copy of compose.yml and checks the guard catches it.
# 3. --boot runs compose.yml with tests/compose.mac-test.yml and tls/compose.tls.yml on this
#    Docker, from the images build-images.sh made (localhost/gateway-server:latest and
#    localhost/caddy:latest): the console through caddy, /api/health 200, the internal API refused
#    through caddy, and over HTTPS with a self-signed certificate a sign-in whose session cookie
#    is Secure. With agent/compose.agent.yml too, the agent host behind caddy's /mcp: the agent
#    host's compose checks (gateway/apps/agent-host, its `compose` test project) sign an agent
#    in with an owner-minted token, refuse no token, a revoked one and one from an issuer the
#    gateway does not trust, and gateway-server's log never holds the token; the agent host's
#    idle memory stays under AGENT_HOST_MEMORY_MIB (150). Images are REGISTRY/<image>:latest,
#    localhost when REGISTRY is unset. Everything it creates is labelled nodescale-test=1 and
#    removed after.
#
# Needs docker compose >= 2.24, jq, and for --boot a Docker daemon, curl and openssl.
# Each check's condition is a string check() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034
set -uo pipefail
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mode="${1:-}"
tmp="$(mktemp -d)"
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }

if ! docker compose version > /dev/null 2>&1; then
  echo "SKIP: test_compose_base.sh needs docker compose"; rm -rf "$tmp"; exit 0
fi

stage() { # stage <dir> [compose.yml to use]: a gateway folder as an installer leaves it
  mkdir -p "$1/tls/certs" "$1/tests" "$1/wsbrd/config" "$1/wsbrd/storage" "$1/wsbrd/backup"
  cp "${2:-$DEPLOY/compose.yml}" "$1/compose.yml"
  cp "$DEPLOY/.env.example" "$1/.env"
  cp "$DEPLOY/tls/compose.tls.yml" "$DEPLOY/tls/tls.caddy" "$1/tls/"
  cp "$DEPLOY/tests/compose.mac-test.yml" "$DEPLOY/tests/compose.agent.mac-test.yml" "$1/tests/"
  mkdir -p "$1/agent" && cp "$DEPLOY"/agent/* "$1/agent/"
  printf '%s\n' 0123456789abcdef0123456789abcdef > "$1/.machine-id"
}

compose() { # compose <dir> <args...>: compose.yml, the Mac overlay and the TLS overlay
  local dir="$1" name="${IT_NAME:-imtest}"; shift
  IT_NAME="$name" IT_PORT="${IT_PORT:-18000}" IT_TLS_PORT="${IT_TLS_PORT:-18443}" \
    docker compose --ansi never --project-directory "$dir" -p "$name" \
    -f "$dir/compose.yml" -f "$dir/tests/compose.mac-test.yml" -f "$dir/tls/compose.tls.yml" \
    ${AGENT:+-f "$dir/agent/compose.agent.yml" -f "$dir/tests/compose.agent.mac-test.yml"} "$@"
}

# The guard's question: does this resolved config still hold a host-only setting?
host_only() { # host_only <config.json> <project dir> -> lists each, empty when none
  # The folder as given and with its links resolved (macOS's /var is /private/var).
  local real; real="$(cd "$2" && pwd -P)"
  jq -r --arg dir "$2" --arg real "$real" '
    (.services | to_entries[] | .key as $s | .value
      | (if .network_mode == "host" then "\($s): network_mode host" else empty end),
        (if (.logging.driver // "") == "journald" then "\($s): journald logging" else empty end),
        (.volumes // [] | .[] | select(.type == "bind")
          | select((.source | startswith($dir + "/") or startswith($real + "/")) | not)
          | select(.source != "/var/run/docker.sock")
          | "\($s): bind of \(.source)")),
    (.volumes // {} | to_entries[] | select(.value.driver_opts) | "volume \(.key): driver_opts")' "$1"
}

# The Mac overlay replaces gateway-server's mounts with a list of its own, which would hide a
# mount compose.yml gains; so every mount of compose.yml's must be in that list or here.
DROPPED_MOUNTS='["/host/etc/resolv.conf", "/host/run/resolvconf", "/var/run/dbus/system_bus_socket"]'

guard() { # guard <dir> -> the host-only settings left, on stdout
  compose "$1" config --format json > "$1/mac.json" 2> "$1/mac.err" || { cat "$1/mac.err"; return; }
  host_only "$1/mac.json" "$1"
  docker compose --ansi never --project-directory "$1" -f "$1/compose.yml" config --format json > "$1/plain.json"
  jq -r --argjson dropped "$DROPPED_MOUNTS" --slurpfile mac "$1/mac.json" '
    [.services["gateway-server"].volumes[].target]
    - [$mac[0].services["gateway-server"].volumes[].target] - $dropped
    | .[] | "gateway-server: mount of \(.) neither kept nor dropped by the Mac overlay"' "$1/plain.json"
}

# ------------------------------------------------------------------ 1. config

base="$tmp/base"; stage "$base"
check "compose.yml resolves with .env.example alone" \
  'docker compose --ansi never --project-directory "$base" -f "$base/compose.yml" config -q 2> "$tmp/err"'
check "and with the TLS overlay" \
  'docker compose --ansi never --project-directory "$base" -f "$base/compose.yml" -f "$base/tls/compose.tls.yml" config -q 2> "$tmp/err"'
check "and with the agent overlay, which adds the agent host and caddy's /mcp route" \
  'docker compose --ansi never --project-directory "$base" -f "$base/compose.yml" -f "$base/agent/compose.agent.yml" config --format json 2> "$tmp/err" | jq -e ".services[\"agent-host\"].network_mode == \"host\" and (.services.caddy.volumes | map(.target) | index(\"/etc/caddy/routes.d/agent-host.caddy\"))" > /dev/null'
check "compose.yml alone has no agent host (a product's files stay as they are)" \
  '! docker compose --ansi never --project-directory "$base" -f "$base/compose.yml" config --services | grep -qx agent-host'
docker compose --ansi never --project-directory "$base" -f "$base/compose.yml" config --format json > "$tmp/base.json"
check "the base alone is host-only in places (the guard has something to guard)" \
  '[ -n "$(host_only "$tmp/base.json" "$base")" ]'

# ------------------------------------------------------------------ 2. the overlay guard

left="$(guard "$base")"
check "the Mac overlay accounts for every host-only setting in compose.yml" '[ -z "$left" ] || { echo "$left" >&2; false; }'
left="$(AGENT=1 guard "$base")"
check "and its agent overlay for every one agent/compose.agent.yml adds" '[ -z "$left" ] || { echo "$left" >&2; false; }'

if [ "$mode" = "--self-test" ]; then
  plant() { # plant <name> <python replacing in compose.yml text s>
    local dir="$tmp/plant-$1"
    python3 -c "import sys; s=open(sys.argv[1]).read(); $2; open(sys.argv[2],'w').write(s)" \
      "$DEPLOY/compose.yml" "$tmp/planted.yml"
    stage "$dir" "$tmp/planted.yml"
    check "a planted $1 is caught" '[ -n "$(guard "$dir")" ]'
  }
  plant "host bind in caddy" 's=s.replace("    healthcheck:\n      # Caddy","    volumes:\n      - /etc/hosts:/etc/hosts:ro\n    healthcheck:\n      # Caddy",1)'
  plant "host network on a new service" 's=s.replace("\nvolumes:\n","  extra:\n    image: busybox\n    network_mode: host\n\nvolumes:\n",1)'
  plant "journald driver on a new service" 's=s.replace("\nvolumes:\n","  extra:\n    image: busybox\n    logging:\n      driver: journald\n\nvolumes:\n",1)'
  plant "volume bound to a host path" 's=s.replace("    healthcheck:\n      # Caddy","    volumes:\n      - extra-data:/extra\n    healthcheck:\n      # Caddy",1).replace("\nvolumes:\n","\nvolumes:\n  extra-data:\n    driver_opts:\n      type: none\n      o: bind\n      device: /var/lib/extra\n",1)'
  plant "new gateway-server mount" 's=s.replace("      - ./wsbrd/backup:/wsbrd/backup\n","      - ./wsbrd/backup:/wsbrd/backup\n      - gateway-data:/extra\n",1)'
fi

# ------------------------------------------------------------------ 3. a run on this Docker

if [ "$mode" = "--boot" ]; then
  for image in gateway-server caddy agent-host; do
    image="${REGISTRY:-localhost}/$image:latest"
    docker image inspect "$image" > /dev/null 2>&1 || { echo "FAIL --boot needs $image (deploy/build-images.sh)"; exit 1; }
  done
  export IT_NAME="imtest-$$" IT_PORT IT_TLS_PORT AGENT=1
  IT_PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
  IT_TLS_PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
  run="$tmp/run"; stage "$run"
  cleanup() { compose "$run" down -v --remove-orphans > /dev/null 2>&1; rm -rf "$tmp"; }
  trap cleanup EXIT
  # The ports and TLS_PORT reach the Mac overlay through IT_PORT/IT_TLS_PORT; caddy's HTTPS port
  # inside the shared namespace is 8443, published on IT_TLS_PORT.
  printf '%s\n' "DEV_DISABLE_AUTH=false" >> "$run/.env"
  openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj "/CN=localhost" \
    -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
    -keyout "$run/tls/certs/key.pem" -out "$run/tls/certs/cert.pem" > /dev/null 2>&1
  # One user, written to the data volume before the server reads it (netns, whose network
  # namespace gateway-server joins, starts first).
  compose "$run" run --rm --entrypoint python gateway-server -c '
import json
from src.infrastructure.auth.auth_rules import pwd_context
json.dump({"tester": {"hash": pwd_context.hash("test-pass-1"), "is_admin": True}}, open("/data/users.json", "w"))
' > "$tmp/users.log" 2>&1
  check "a user is written to the data volume" '[ $? -eq 0 ] || { cat "$tmp/users.log" >&2; false; }'
  compose "$run" up -d gateway-server caddy docker-proxy agent-host > "$tmp/up.log" 2>&1
  check "compose.yml with the overlays starts" '[ $? -eq 0 ] || { cat "$tmp/up.log" >&2; false; }'
  base_url="http://127.0.0.1:$IT_PORT"
  deadline=$((SECONDS + 240))
  until [ "$(curl -s -o /dev/null -w '%{http_code}' "$base_url/api/health")" = 200 ] || (( SECONDS > deadline )); do sleep 3; done
  check "/api/health through caddy answers 200" '[ "$(curl -s -o /dev/null -w "%{http_code}" "$base_url/api/health")" = 200 ]'
  check "the console's page is served through caddy" 'curl -s "$base_url/" | grep -qi "<!doctype html"'
  check "caddy refuses the internal API" '[ "$(curl -s -o /dev/null -w "%{http_code}" "$base_url/api/internal/diag/health")" = 403 ]'
  check "HTTPS with the owner's certificate answers /api/health" \
    '[ "$(curl -s --cacert "$run/tls/certs/cert.pem" -o /dev/null -w "%{http_code}" "https://localhost:$IT_TLS_PORT/api/health")" = 200 ]'
  curl -s --cacert "$run/tls/certs/cert.pem" -D "$tmp/headers" -o "$tmp/login.json" \
    -H 'Content-Type: application/json' -d '{"username":"tester","password":"test-pass-1"}' \
    "https://localhost:$IT_TLS_PORT/api/v1/auth/login"
  check "a sign-in over HTTPS sets a Secure session cookie" 'grep -i "^set-cookie: session=" "$tmp/headers" | grep -qi "; secure"'
  curl -s -D "$tmp/headers-http" -o /dev/null -H 'Content-Type: application/json' \
    -d '{"username":"tester","password":"test-pass-1"}' "$base_url/api/v1/auth/login"
  check "over HTTP the cookie stays as gateway-server sets it" 'grep -i "^set-cookie: session=" "$tmp/headers-http" | grep -vqi "secure"'
  # The agent host behind caddy: the checks are the agent host's compose test project. Its
  # agent signs in with the tester's own agent key, and it writes each key and token it used,
  # one per line, so the logs can be searched for them here.
  check "/mcp with no token is a 401 with a Bearer challenge" \
    'curl -s -D - -o /dev/null -X POST "$base_url/mcp" | grep -qi "^www-authenticate: bearer"'
  AGENT_HOST_COMPOSE_URL="$base_url" AGENT_HOST_COMPOSE_USER=tester AGENT_HOST_COMPOSE_PASSWORD=test-pass-1 \
    AGENT_HOST_COMPOSE_TOKENS="$tmp/agent-tokens" \
    pnpm --dir "$DEPLOY/../gateway/apps/agent-host" exec vitest run --project compose --reporter=verbose > "$tmp/agent.log" 2>&1
  check "the agent host's compose checks pass through caddy" '[ $? -eq 0 ] || { tail -60 "$tmp/agent.log" >&2
    echo "== agent-host log" >&2; docker logs --tail 30 "$IT_NAME-agent-host" >&2 2>&1
    echo "== gateway-server log, agent lines" >&2; docker logs "$IT_NAME-gateway-server" 2>&1 | grep -i -E "agent|assert|Traceback|Error" | tail -30 >&2; false; }'
  docker logs "$IT_NAME-gateway-server" > "$tmp/gateway.log" 2>&1
  check "gateway-server's log never holds an agent key or token" \
    '[ -s "$tmp/agent-tokens" ] && ! grep -qFf "$tmp/agent-tokens" "$tmp/gateway.log"'
  check "and it did sign an agent in with the tester's key" 'grep -q "Opened an agent key session: user=tester" "$tmp/gateway.log"'
  check "the operator agent's rename is an audit line naming the tester via agent" \
    'grep "rename_node" "$tmp/gateway.log" | grep -q "tester via agent"'
  sleep 10
  mem="$(docker stats --no-stream --format "{{.MemUsage}}" "$IT_NAME-agent-host" | python3 -c '
import re, sys
v, unit = re.match(r"([\d.]+)\s*([KMG]i?B)", sys.stdin.read()).groups()
print(round(float(v) * {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "kB": 1 / 1000, "MB": 1, "GB": 1000}[unit]))')"
  check "the agent host's idle memory, ${mem} MiB, is under ${AGENT_HOST_MEMORY_MIB:-150} MiB" '[ "$mem" -lt "${AGENT_HOST_MEMORY_MIB:-150}" ]'
  check "every container is labelled nodescale-test=1" \
    '[ "$(docker ps -a --filter "name=$IT_NAME-" --format "{{.Label \"nodescale-test\"}}" | sort -u)" = 1 ]'
  { echo "== ports"; echo "http $IT_PORT https $IT_TLS_PORT"; echo "== login over HTTPS"; cat "$tmp/headers"
    echo "== agent host"; grep -E "✓|×|Tests " "$tmp/agent.log"; echo "idle memory ${mem} MiB"; } > "${BOOT_EVIDENCE:-/dev/null}"
  # Credentials stay inside the test; the evidence keeps only the headers' cookie flags.
  [ -n "${BOOT_EVIDENCE:-}" ] && sed -i.bak 's/session=[^;]*/session=<redacted>/' "$BOOT_EVIDENCE" && rm -f "$BOOT_EVIDENCE.bak"
else
  rm -rf "$tmp"
fi

echo "test_compose_base: $fails failed"
[ "$fails" -eq 0 ]
