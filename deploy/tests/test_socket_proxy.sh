#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# docker-proxy answers only the Docker API calls gateway-server makes (proxy/haproxy.cfg).
#
# The Docker socket is root on the host, and every process on the gateway can reach the proxy
# on the loopback. So the proxy must refuse container create, exec, and inspect of openthread
# (whose environment holds the Thread network key), and still let gateway-server restart wsbrd.
#
# Two parts:
#
# - The files, always: the configuration ends in a 403 for everything it did not allow, binds
#   the loopback alone, and allows paths by exact pattern; compose.yml runs HAProxy on the
#   mounted file and no compose file turns on the image's own switches (POST, CONTAINERS, ...).
# - A live proxy, when a Docker daemon answers and has the proxy's image (it is never pulled
#   here): stand-in containers for wsbrd, openthread and zigbee2mqtt, and the proxy in a network
#   namespace of its own, running this configuration with the stand-ins' names. A client on
#   the proxy's loopback sends each call, and the answers are checked. Without a daemon or the
#   image the live part says SKIP and why.
#
# Environment:
#   PROXY_TEST_PREFIX  the stand-ins' and the proxy's name prefix (default proxytest-<pid>);
#                      lowercase letters, digits and hyphens
#   NODESCALE_LABELS   labels for every container it makes (default --label nodescale-test=1)
#
# It removes the containers it made, and only those, whatever happens.
#
#     bash deploy/tests/test_socket_proxy.sh
set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
deploy="$(dirname "$here")"
cfg="$deploy/proxy/haproxy.cfg"
compose="$deploy/compose.yml"

failures=0
ok() { echo "ok   $*"; }
fail() { echo "FAIL $*"; failures=$((failures + 1)); }
check() { # check <name> <command>
  if eval "$2"; then ok "$1"; else fail "$1"; fi
}

# ------------------------------------------------------------------ the files

rules="$(grep -E '^[[:space:]]*http-request[[:space:]]' "$cfg")"
check "the last http-request rule refuses with 403" \
  '[ "$(tail -n 1 <<< "$rules" | xargs)" = "http-request deny deny_status 403" ]'
check "every rule before it allows, and only on a method and a named path" \
  '! sed "\$d" <<< "$rules" | grep -vqE "^[[:space:]]*http-request allow if (get|post) [a-z_]+$"'
check "it listens on 127.0.0.1:2375 alone" \
  '[ "$(grep -E "^[[:space:]]*bind[[:space:]]" "$cfg" | xargs)" = "bind 127.0.0.1:2375" ]'
# Each path pattern: the optional API version, then /containers/ and literal names, verbs and
# alternatives, anchored at the end. No wildcard can widen it.
patterns_ok=1 version='^(/v[0-9]+[.][0-9]+)?' literal='^/containers/[a-z0-9/()|_]+[$]$'
while read -r p; do
  [[ "$p" == "$version"* && "${p#"$version"}" =~ $literal ]] || { patterns_ok=0; echo "  pattern: $p"; }
done < <(awk '$1 == "acl" && $3 == "path" { print $6 }' "$cfg")
check "every path pattern is anchored at both ends and has no wildcard" '[ "$patterns_ok" = 1 ]'
# undefined_acls <file>: each acl an allow rule names that no acl line defines (HAProxy refuses
# the whole file on one).
undefined_acls() {
  comm -23 \
    <(awk '$1 == "http-request" && $2 == "allow" && $3 == "if" { for (i = 4; i <= NF; i++) print $i }' "$1" | sort -u) \
    <(awk '$1 == "acl" { print $2 }' "$1" | sort -u)
}
# live_cfg <wsbrd name> <openthread name> <zigbee2mqtt name>: the configuration with other container names in its
# path patterns, and nothing else changed: the acl names stay, so every rule still finds its acl.
live_cfg() {
  awk -v w="$1" -v o="$2" -v z="$3" '$1 == "acl" && $3 == "path" { gsub(/wsbrd/, w, $6); gsub(/openthread/, o, $6); gsub(/zigbee2mqtt/, z, $6) } { print }' "$cfg"
}
check "every acl a rule names is defined" '[ -z "$(undefined_acls "$cfg")" ]'
live_cfg check-wsbrd check-openthread check-zigbee > "${TMPDIR:-/tmp}/socket-proxy-check-$$.cfg"
check "the live test's renamed configuration still defines every acl its rules name" \
  '[ -z "$(undefined_acls "${TMPDIR:-/tmp}/socket-proxy-check-$$.cfg")" ] && grep -qF "/containers/check-wsbrd/json" "${TMPDIR:-/tmp}/socket-proxy-check-$$.cfg"'
rm -f "${TMPDIR:-/tmp}/socket-proxy-check-$$.cfg"
check "openthread's inspect is not allowed" \
  '! grep -E "^[[:space:]]*acl[[:space:]]" "$cfg" | grep -E "openthread" | grep -qE "/json"'
proxy_block="$(awk '/^  docker-proxy:/ { on = 1; print; next } on && /^  [a-z]/ { exit } on { print }' "$compose")"
check "compose.yml mounts the configuration read-only" \
  'grep -qF -- "- ./proxy/haproxy.cfg:/usr/local/etc/haproxy/haproxy.cfg:ro" <<< "$proxy_block"'
check "compose.yml runs HAProxy on the mounted file, not the image's entrypoint" \
  'grep -qF "entrypoint: [haproxy, -W, -db, -f, /usr/local/etc/haproxy/haproxy.cfg]" <<< "$proxy_block"'
check "no compose file sets the image's switches" \
  '! grep -rnE --include="compose*.yml" "^[[:space:]]*-?[[:space:]]*(POST|CONTAINERS|CONTAINER_NAMES|EXEC|IMAGES|INFO|ALLOW_RESTARTS|ALLOW_START|ALLOW_STOP)=" "$deploy"'

# ------------------------------------------------------------------ a live proxy

image="$(sed -n 's/^[[:space:]]*image:[[:space:]]*\(ghcr\.io\/tecnativa\/docker-socket-proxy:[^[:space:]]*\).*/\1/p' "$compose" | head -n 1)"
live_skip=""
if [ -z "$image" ]; then
  fail "compose.yml names the docker-socket-proxy image"
elif ! command -v docker > /dev/null 2>&1 || ! docker info > /dev/null 2>&1; then
  live_skip="no Docker daemon answers"
elif ! docker image inspect "$image" > /dev/null 2>&1; then
  live_skip="$image is not on this Docker, and this test never pulls"
fi

if [ -n "$live_skip" ]; then
  echo "SKIP the live proxy: $live_skip"
else
  prefix="${PROXY_TEST_PREFIX:-proxytest-$$}"
  if ! [[ "$prefix" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
    echo "test_socket_proxy: PROXY_TEST_PREFIX must be lowercase letters, digits and hyphens" >&2
    exit 2
  fi
  read -r -a labels <<< "${NODESCALE_LABELS:---label nodescale-test=1}"
  wsbrd="$prefix-wsbrd" ot="$prefix-openthread" zb="$prefix-zigbee" proxy="$prefix-proxy"
  marker="proxy-test-marker-$$-$RANDOM"
  made=()
  tmp="$(mktemp -d)"
  cleanup() {
    [ "${#made[@]}" -eq 0 ] || docker rm -f "${made[@]}" > /dev/null 2>&1
    rm -rf "$tmp"
  }
  trap cleanup EXIT

  run_sleeper() { # run_sleeper <name> [docker run args...]
    local name="$1"; shift
    docker run -d --pull never "${labels[@]}" --name "$name" "$@" --entrypoint sleep "$image" 3600 > /dev/null &&
      made+=("$name")
  }

  live_cfg "$wsbrd" "$ot" "$zb" > "$tmp/haproxy.cfg"

  up=1
  run_sleeper "$wsbrd" || up=0
  run_sleeper "$ot" -e "PROXY_TEST_SECRET=$marker" || up=0
  run_sleeper "$zb" || up=0
  if [ "$up" = 1 ] &&
    docker create "${labels[@]}" --name "$proxy" -v /var/run/docker.sock:/var/run/docker.sock:ro \
      --entrypoint haproxy "$image" -W -db -f /usr/local/etc/haproxy/haproxy.cfg > /dev/null; then
    made+=("$proxy")
    docker cp "$tmp/haproxy.cfg" "$proxy:/usr/local/etc/haproxy/haproxy.cfg" > /dev/null &&
      docker start "$proxy" > /dev/null || up=0
  else
    up=0
  fi

  # call <method> <path>: the status line's code, with the body in $tmp/body. The client is
  # busybox wget inside the proxy's own container, so it is on the proxy's loopback.
  call() {
    local args=(wget -S -O - "http://127.0.0.1:2375$2")
    [ "$1" = POST ] && args=(wget -S -O - --post-data '' "http://127.0.0.1:2375$2")
    docker exec "$proxy" "${args[@]}" > "$tmp/body" 2> "$tmp/head"
    grep -oE 'HTTP/1\.[01] [0-9]{3}' "$tmp/head" | head -n 1 | awk '{ print $2 }'
  }

  if [ "$up" = 1 ]; then
    for _ in $(seq 1 20); do
      [ "$(call GET /containers/json)" = 200 ] && break
      sleep 0.5
    done
  fi
  if [ "$up" != 1 ] || [ "$(call GET /containers/json)" != 200 ]; then
    fail "the live proxy starts and answers"
    # HAProxy names each refused line in an [ALERT] before its summary; print them all.
    docker logs "$proxy" 2>&1 | grep -E '\[(ALERT|WARNING)\]' | sed 's/^/  docker logs: /'
    docker logs "$proxy" 2>&1 | tail -n 3 | sed 's/^/  docker logs: /'
  else
    echo "live: a proxy on this Docker ($(docker version --format '{{.Server.Version}}' 2>/dev/null)), stand-ins $wsbrd, $ot and $zb"
    refused() { # refused <method> <path>
      local code; code="$(call "$1" "$2")"
      if [ "$code" = 403 ]; then ok "403 for $1 $2"; else fail "403 for $1 $2 (got ${code:-no answer})"; fi
    }
    answered() { # answered <method> <path> <code>
      local code; code="$(call "$1" "$2")"
      if [ "$code" = "$3" ]; then ok "$3 for $1 $2"; else fail "$3 for $1 $2 (got ${code:-no answer})"; fi
    }
    started_at() { docker inspect --format '{{.State.StartedAt}}' "$1"; }

    # What no caller may do.
    refused POST /containers/create
    refused POST /v1.47/containers/create
    refused POST "/containers/create?name=$prefix-made"
    refused POST "/containers/$wsbrd/exec"
    refused POST "/containers/$ot/exec"
    refused GET "/containers/$ot/json"
    refused GET "/v1.47/containers/$ot/json"
    refused GET "/containers/${ot%d}%64/json"
    refused GET "/containers/$wsbrd/archive?path=/etc"
    refused POST "/containers/$wsbrd/kill"
    refused POST "/containers/$ot/restart"
    refused GET "/containers/$zb/json"
    refused POST "/containers/$zb/exec"
    refused POST "/containers/$zb/restart"
    refused GET "/containers/$zb/logs?stdout=1"
    refused GET "/containers/$proxy/json"
    refused POST "/containers/$proxy/stop"
    refused GET /_ping
    refused GET /info
    refused GET /images/json
    refused GET /events
    refused GET /containers/json/../../info
    check "no container was made by name" '! docker container inspect "$prefix-made" > /dev/null 2>&1'

    # What gateway-server does.
    answered GET "/containers/json?all=1&filters=%7B%22name%22%3A%5B%22$wsbrd%22%5D%7D" 200
    check "the list names wsbrd" 'grep -qF "\"/$wsbrd\"" "$tmp/body"'
    answered GET /containers/json 200
    check "the list carries no container's environment" '! grep -qF "$marker" "$tmp/body"'
    answered GET "/containers/$wsbrd/json" 200
    check "wsbrd's inspect body is Docker's" 'grep -qF "\"StartedAt\"" "$tmp/body"'
    before="$(started_at "$wsbrd")"
    sleep 1
    answered POST "/containers/$wsbrd/restart?t=1" 204
    check "wsbrd was restarted" '[ "$(started_at "$wsbrd")" != "$before" ]'
    answered POST "/v1.47/containers/$wsbrd/stop?t=1" 204
    answered POST "/containers/$wsbrd/start" 204
    check "wsbrd runs again" '[ "$(docker inspect --format "{{.State.Status}}" "$wsbrd")" = running ]'
    answered GET "/containers/$wsbrd/logs?stdout=1&stderr=1&tail=1" 200
    answered GET "/containers/$ot/logs?stdout=1&stderr=1&tail=1" 200
    answered POST "/containers/$ot/stop?t=1" 204
    answered POST "/containers/$ot/start" 204
    check "openthread runs again" '[ "$(docker inspect --format "{{.State.Status}}" "$ot")" = running ]'
    answered POST "/containers/$zb/stop?t=1" 204
    answered POST "/v1.47/containers/$zb/start" 204
    check "zigbee2mqtt runs again" '[ "$(docker inspect --format "{{.State.Status}}" "$zb")" = running ]'
  fi
fi

echo "test_socket_proxy: $failures failed"
[ "$failures" -eq 0 ]
