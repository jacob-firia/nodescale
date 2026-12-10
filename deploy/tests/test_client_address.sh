#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# gateway-server sees each client's own address, over HTTP on :8000 and over HTTPS on :8443,
# and the scheme the client used, which decides whether its session cookie is Secure.
#
# The HTTPS site (tls/tls.caddy) forwards to the :8000 site on the loopback, which forwards to
# gateway-server. Unless the :8000 site trusts the loopback as a proxy, it replaces the HTTPS
# site's X-Forwarded-For with 127.0.0.1, and every HTTPS client looks like one address to the
# limits gateway-server keeps per address. A client must still never set the address itself.
# The same trust carries the HTTPS site's X-Forwarded-Proto to gateway-server, and a client
# must never set the scheme itself either.
#
# Two parts:
#
# - The files, always: the Caddyfile's global options trust the loopback alone, and the HTTPS
#   site forwards to the :8000 site.
# - A live proxy, when a Docker daemon answers and has the caddy and gateway-server images
#   (deploy/build-images.sh; never pulled here): caddy runs this Caddyfile and tls.caddy with a
#   certificate made here, on a network of its own. In caddy's network namespace an upstream on
#   127.0.0.1:8080 runs uvicorn with gateway-server's proxy settings (proxy headers on, only
#   127.0.0.1 trusted) and answers with the client address it decided, or at /scheme the
#   scheme. A client container on the same network calls both sites, with and without a forged
#   X-Forwarded-For or X-Forwarded-Proto, and each answer must be the client container's own
#   address, and the scheme it used. Without a daemon or the images the live part says SKIP and
#   why.
#
# Environment:
#   REGISTRY           the images' registry, as build-images.sh --registry gave it (default localhost)
#   ADDR_TEST_PREFIX   the containers' and network's name prefix (default addrtest-<pid>);
#                      lowercase letters, digits and hyphens
#   NODESCALE_LABELS   labels for everything it makes (default --label nodescale-test=1)
#
# It removes the containers and the network it made, and only those, whatever happens.
#
#     bash deploy/tests/test_client_address.sh
set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
deploy="$(dirname "$here")"
caddyfile="$deploy/caddy/Caddyfile"
tls_site="$deploy/tls/tls.caddy"

failures=0
ok() { echo "ok   $*"; }
fail() { echo "FAIL $*"; failures=$((failures + 1)); }
check() { # check <name> <command>
  if eval "$2"; then ok "$1"; else fail "$1"; fi
}

# ------------------------------------------------------------------ the files

# The global options block: the first block in the file, before any site or import.
global="$(awk '/^[[:space:]]*#/ || /^[[:space:]]*$/ { next } { print } /^}/ { exit }' "$caddyfile")"
check "the Caddyfile opens with a global options block" '[ "$(head -n 1 <<< "$global" | xargs)" = "{" ]'
check "it trusts exactly the loopback as a proxy" \
  '[ "$(grep -E "^[[:space:]]*trusted_proxies[[:space:]]" <<< "$global" | xargs)" = "trusted_proxies static 127.0.0.1/32 ::1/128" ]'
check "no other line in the Caddyfile names trusted_proxies" \
  '[ "$(grep -cE "^[[:space:]]*trusted_proxies[[:space:]]" "$caddyfile")" = 1 ]'
check "the HTTPS site forwards to the :8000 site on the loopback" \
  'grep -qE "^[[:space:]]*reverse_proxy 127\.0\.0\.1:8000([[:space:]]|$)" "$tls_site"'

# ------------------------------------------------------------------ a live proxy

registry="${REGISTRY:-localhost}"
caddy_image="$registry/caddy:latest"
server_image="$registry/gateway-server:latest"
live_skip=""
if ! command -v docker > /dev/null 2>&1 || ! docker info > /dev/null 2>&1; then
  live_skip="no Docker daemon answers"
elif ! command -v openssl > /dev/null 2>&1; then
  live_skip="no openssl to make the test certificate"
else
  for image in "$caddy_image" "$server_image"; do
    docker image inspect "$image" > /dev/null 2>&1 ||
      { live_skip="$image is not on this Docker (deploy/build-images.sh), and this test never pulls"; break; }
  done
fi

if [ -n "$live_skip" ]; then
  echo "SKIP the live proxy: $live_skip"
else
  prefix="${ADDR_TEST_PREFIX:-addrtest-$$}"
  if ! [[ "$prefix" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
    echo "test_client_address: ADDR_TEST_PREFIX must be lowercase letters, digits and hyphens" >&2
    exit 2
  fi
  read -r -a labels <<< "${NODESCALE_LABELS:---label nodescale-test=1}"
  net="$prefix-net" caddy="$prefix-caddy" upstream="$prefix-upstream" client="$prefix-client"
  made=()
  net_made=0
  tmp="$(mktemp -d)"
  cleanup() {
    [ "${#made[@]}" -eq 0 ] || docker rm -f "${made[@]}" > /dev/null 2>&1
    [ "$net_made" = 0 ] || docker network rm "$net" > /dev/null 2>&1
    rm -rf "$tmp"
  }
  trap cleanup EXIT

  mkdir -p "$tmp/tls"
  openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj "/CN=$caddy" \
    -keyout "$tmp/tls/key.pem" -out "$tmp/tls/cert.pem" > "$tmp/openssl.log" 2>&1
  chmod 644 "$tmp/tls/key.pem"

  # The upstream: uvicorn with the settings gateway-server runs with, answering the client
  # address it decided from the socket peer and X-Forwarded-For, or at /scheme the scheme it
  # decided from X-Forwarded-Proto.
  cat > "$tmp/echo_client.py" << 'EOF'
async def app(scope, receive, send):
    if scope["type"] != "http":
        return
    # uvicorn sets no host when every hop in X-Forwarded-For is trusted: say so rather than fail.
    client = scope.get("client")
    body = str(client[0] if client and client[0] else "none").encode()
    if scope["path"] == "/scheme":
        body = scope["scheme"].encode()
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": body})
EOF
  # The client: one GET, printing the answer's body; TLS is the test's own certificate. A second
  # argument is a forged X-Forwarded-For, a third a forged X-Forwarded-Proto.
  cat > "$tmp/get.py" << 'EOF'
import ssl, sys, urllib.request
url, forged, proto = (sys.argv[1:] + ["", ""])[:3]
headers = {"X-Forwarded-For": forged} if forged else {}
if proto:
    headers["X-Forwarded-Proto"] = proto
context = ssl._create_unverified_context()
with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=5, context=context) as answer:
    print(answer.read().decode())
EOF

  up=1
  docker network create "${labels[@]}" "$net" > /dev/null && net_made=1 || up=0
  if [ "$up" = 1 ] && docker create "${labels[@]}" --name "$caddy" --network "$net" -e TLS_PORT=8443 \
    "$caddy_image" > /dev/null; then
    made+=("$caddy")
    docker cp "$caddyfile" "$caddy:/etc/caddy/Caddyfile" > /dev/null &&
      docker cp "$tls_site" "$caddy:/etc/caddy/sites.d/tls.caddy" > /dev/null &&
      docker cp "$tmp/tls" "$caddy:/etc/caddy/tls" > /dev/null &&
      docker start "$caddy" > /dev/null || up=0
  else
    up=0
  fi
  if [ "$up" = 1 ] && docker create "${labels[@]}" --name "$upstream" --network "container:$caddy" \
    --workdir /tmp --entrypoint python "$server_image" -m uvicorn echo_client:app \
    --host 127.0.0.1 --port 8080 --proxy-headers --forwarded-allow-ips 127.0.0.1 > /dev/null; then
    made+=("$upstream")
    docker cp "$tmp/echo_client.py" "$upstream:/tmp/echo_client.py" > /dev/null &&
      docker start "$upstream" > /dev/null || up=0
  else
    up=0
  fi
  if [ "$up" = 1 ] && docker create "${labels[@]}" --name "$client" --network "$net" \
    --entrypoint sleep "$server_image" 600 > /dev/null; then
    made+=("$client")
    docker cp "$tmp/get.py" "$client:/tmp/get.py" > /dev/null && docker start "$client" > /dev/null || up=0
  else
    up=0
  fi

  get() { # get <url> [forged X-Forwarded-For] [forged X-Forwarded-Proto]: the upstream's answer
    docker exec "$client" python /tmp/get.py "$@" 2> "$tmp/get.err"
  }

  if [ "$up" = 1 ]; then
    for _ in $(seq 1 30); do
      [ -n "$(get "http://$caddy:8000/" 2> /dev/null)" ] && [ -n "$(get "https://$caddy:8443/" 2> /dev/null)" ] && break
      sleep 0.5
    done
  fi
  own="$(docker inspect --format "{{(index .NetworkSettings.Networks \"$net\").IPAddress}}" "$client" 2> /dev/null)"
  if [ "$up" != 1 ] || [ -z "$own" ] || [ -z "$(get "https://$caddy:8443/")" ]; then
    fail "the live proxy starts and answers on both sites"
    for name in "${made[@]}"; do docker logs "$name" 2>&1 | tail -n 5 | sed "s/^/  $name: /"; done
    sed 's/^/  client: /' "$tmp/get.err" 2> /dev/null
  else
    echo "live: caddy $(docker exec "$caddy" caddy version 2> /dev/null | awk '{ print $1 }'), client $own"
    sees() { # sees <name> <url> [forged]
      local got; got="$(get "${@:2}")"
      if [ "$got" = "$own" ]; then ok "$1"; else fail "$1 (got ${got:-no answer}, the client is $own)"; fi
    }
    sees "over HTTP gateway-server sees the client's address" "http://$caddy:8000/"
    sees "over HTTPS gateway-server sees the client's address, not the loopback" "https://$caddy:8443/"
    sees "over HTTP a forged X-Forwarded-For is not believed" "http://$caddy:8000/" 9.9.9.9
    sees "over HTTPS a forged X-Forwarded-For is not believed" "https://$caddy:8443/" 9.9.9.9
    sees "over HTTPS a forged loopback X-Forwarded-For is not believed" "https://$caddy:8443/" 127.0.0.1
    scheme() { # scheme <name> <want> <url> [forged X-Forwarded-For] [forged X-Forwarded-Proto]
      local got; got="$(get "${@:3}")"
      if [ "$got" = "$2" ]; then ok "$1"; else fail "$1 (got ${got:-no answer}, not $2)"; fi
    }
    scheme "over HTTP gateway-server sees http" http "http://$caddy:8000/scheme"
    scheme "over HTTPS gateway-server sees https" https "https://$caddy:8443/scheme"
    scheme "over HTTP a forged X-Forwarded-Proto is not believed" http "http://$caddy:8000/scheme" "" https
  fi
fi

[ "$failures" -eq 0 ] && echo "test_client_address: ok" || echo "test_client_address: $failures failed"
[ "$failures" -eq 0 ]
