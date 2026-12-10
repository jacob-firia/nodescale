#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Boot a built gateway-server image on its mock mesh and check it serves.
#
#     bash deploy/tests/test_image_boot.sh <image>
#
# 1. With no network at all, the image composes the reference application:
#    the entry point resolves its app, which builds, with its routes.
# 2. Started on the mock mesh, /api/health answers 200 and /api/v1/nodes
#    lists the reference application's mock nodes. Sign-in is turned off for
#    this run (DEV_DISABLE_AUTH), so the check does not depend on how a
#    gateway gets its first user. The server listens on every address of
#    its container (API_HOST), since Docker publishes the port from outside
#    it; on a gateway it is the loopback.
#
# The container carries the labels in IMAGE_TEST_LABELS (default
# "--label nodescale-test=1") and is removed at the end, whatever happened.
# Environment: DOCKER (default docker), BOOT_TIMEOUT seconds (default 180).
set -euo pipefail
[[ $# -eq 1 ]] || { echo "usage: $0 <image>" >&2; exit 2; }
image=$1
DOCKER="${DOCKER:-docker}"
timeout="${BOOT_TIMEOUT:-180}"
read -r -a labels <<< "${IMAGE_TEST_LABELS:---label nodescale-test=1}"
name="gateway-boot-$$-$RANDOM"
cleanup() { "$DOCKER" rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT

echo "== compose with no network"
"$DOCKER" run --rm --network none "${labels[@]}" --entrypoint python "$image" -c '
import importlib, os
from src.cli.serve import run
target = run.prepare(os.environ)
module, _, attr = target.partition(":")
app = getattr(importlib.import_module(module), attr)
paths = app.openapi().get("paths", {})
assert target == "src.composition.demo:app", target
assert len(paths) > 100, len(paths)
print(f"boot\ttarget\t{target}\nboot\troutes\t{len(app.routes)}\nboot\topenapi-paths\t{len(paths)}")
'

echo "== serve on the mock mesh"
"$DOCKER" run -d --name "$name" "${labels[@]}" -e DEV_DISABLE_AUTH=true -e API_HOST=0.0.0.0 -p 127.0.0.1::8000 "$image" >/dev/null
port=$("$DOCKER" port "$name" 8000/tcp | head -1 | sed 's/.*://')
base="http://127.0.0.1:$port"
deadline=$((SECONDS + timeout))
until [[ "$(curl -s -o /dev/null -w '%{http_code}' "$base/api/health" || true)" == 200 ]]; do
  if (( SECONDS > deadline )) || [[ "$("$DOCKER" inspect -f '{{.State.Running}}' "$name")" != true ]]; then
    echo "FAIL /api/health never answered 200" >&2; "$DOCKER" logs --tail 60 "$name" >&2; exit 1
  fi
  sleep 2
done
echo "ok   /api/health 200"

count=0
until (( count > 0 )); do
  body=$(curl -s "$base/api/v1/nodes" || true)
  count=$(printf '%s' "$body" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except ValueError:
    print(0); sys.exit()
items = d.get("data", d) if isinstance(d, dict) else d
if isinstance(items, dict):
    items = items.get("items") or items.get("nodes") or []
print(len(items) if isinstance(items, list) else 0)')
  if (( count == 0 && SECONDS > deadline )); then
    echo "FAIL /api/v1/nodes listed no nodes: ${body:0:300}" >&2; "$DOCKER" logs --tail 60 "$name" >&2; exit 1
  fi
  (( count > 0 )) || sleep 2
done
echo "ok   /api/v1/nodes lists $count mock nodes"
"$DOCKER" exec "$name" python -c 'import os; print("ok   GATEWAY_PRODUCT", os.environ["GATEWAY_PRODUCT"], "AUTH_USERS_FILE", os.environ["AUTH_USERS_FILE"])'
