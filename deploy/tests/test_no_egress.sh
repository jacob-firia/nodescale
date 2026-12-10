#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The console on a gateway with no route out: every page loads, and asks no other host for
# anything.
#
#     bash deploy/tests/test_no_egress.sh            # images from deploy/build-images.sh
#     REGISTRY=name bash deploy/tests/test_no_egress.sh   # images built with --registry name
#
# compose.yml runs with tests/compose.mac-test.yml and tests/compose.no-egress.yml: gateway-server
# and caddy on an internal Docker network (no gateway, no NAT), the mock fleet, and a browser on
# the same network (tests/no_egress_browser.py) that signs in, visits every console page, and
# fails on any request to another host, on the bundled table-header font loading on no page, or
# on a map tile. Everything it creates is labelled nodescale-test=1 and removed after.
# EVIDENCE=<file> keeps the browser's report.
#
# Needs a Docker daemon with compose >= 2.24 and the gateway-server and caddy images. The browser's
# image (tests/browser.Dockerfile, Playwright's pinned by digest) is built first, with a route out;
# it is kept, labelled nodescale-test=1, so a second run builds nothing.
# Each check's condition is a string check() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034
set -uo pipefail
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REGISTRY="${REGISTRY:-localhost}"
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }

for image in "$REGISTRY/gateway-server:latest" "$REGISTRY/caddy:latest"; do
  docker image inspect "$image" > /dev/null 2>&1 || { echo "FAIL needs $image (deploy/build-images.sh)"; exit 1; }
done

tmp="$(mktemp -d)"; run="$tmp/run"
export IT_NAME="noegress-$$" IT_PORT=1 IT_TLS_PORT=1
mkdir -p "$run/tests" "$run/out" "$run/wsbrd/config" "$run/wsbrd/storage" "$run/wsbrd/backup"
cp "$DEPLOY/compose.yml" "$run/"
cp "$DEPLOY/.env.example" "$run/.env"
cp "$DEPLOY/tests/compose.mac-test.yml" "$DEPLOY/tests/compose.no-egress.yml" \
  "$DEPLOY/tests/no_egress_browser.py" "$DEPLOY/tests/browser.Dockerfile" "$run/tests/"
printf '%s\n' 0123456789abcdef0123456789abcdef > "$run/.machine-id"
# The reference application's mock fleet, with the dev routes that start it and make it advertise.
printf '%s\n' "REGISTRY=$REGISTRY" "DEV_DISABLE_AUTH=false" "DEV_MOCKNET_DEFAULT_SCENARIO=learned_app" \
  "DEV_ENABLE_DEV_ENDPOINTS=true" >> "$run/.env"

compose() {
  docker compose --ansi never --project-directory "$run" -p "$IT_NAME" -f "$run/compose.yml" \
    -f "$run/tests/compose.mac-test.yml" -f "$run/tests/compose.no-egress.yml" "$@"
}
cleanup() { compose --profile no-egress down -v --remove-orphans > /dev/null 2>&1; rm -rf "$tmp"; }
trap cleanup EXIT

# The browser's image, built while there is still a route out.
compose --profile no-egress build browser > "$tmp/build.log" 2>&1
check "the browser's image builds" '[ $? -eq 0 ] || { cat "$tmp/build.log" >&2; false; }'
# One user, written to the data volume before the server reads it (netns, whose network
# namespace gateway-server joins, starts first).
compose run --rm --entrypoint python gateway-server -c '
import json
from src.infrastructure.auth.auth_rules import pwd_context
json.dump({"tester": {"hash": pwd_context.hash("test-pass-1"), "is_admin": True}}, open("/data/users.json", "w"))
' > "$tmp/users.log" 2>&1
check "a user is written to the data volume" '[ $? -eq 0 ] || { cat "$tmp/users.log" >&2; false; }'
compose up -d gateway-server caddy > "$tmp/up.log" 2>&1
check "the gateway starts on the internal network" '[ $? -eq 0 ] || { cat "$tmp/up.log" >&2; false; }'
check "the network has no route out" \
  '[ "$(docker network inspect "${IT_NAME}_noegress" --format "{{.Internal}}")" = true ]'
compose --profile no-egress run --rm browser > "$tmp/browser.log" 2>&1
browser_status=$?
sed 's/^/     /' "$tmp/browser.log"
check "the browser loads every page and asks no other host for anything" \
  '[ "$browser_status" = 0 ] && grep -qx PASS "$tmp/browser.log"'
[ -n "${EVIDENCE:-}" ] && [ -f "$run/out/no-egress.json" ] && cp "$run/out/no-egress.json" "$EVIDENCE"
check "every container is labelled nodescale-test=1" \
  '[ "$(docker ps -a --filter "name=$IT_NAME-" --format "{{.Label \"nodescale-test\"}}" | sort -u)" = 1 ]'

echo "test_no_egress: $fails failed"
[ "$fails" -eq 0 ]
