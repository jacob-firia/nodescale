#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# compose.yml, unchanged, on a Linux host: the gateway's services start from a release bundle,
# the console answers through caddy, and docker-proxy listens on the loopback alone.
#
#     bash deploy/tests/test_base_on_linux.sh BUNDLE_DIR
#
# BUNDLE_DIR is a release bundle from `deploy/build-images.sh --bundle` for this machine's
# architecture. The host is a container (tests/host/Dockerfile): Debian 13 booting systemd, with
# journald and a Docker daemon of its own, run privileged, so compose.yml's host networking,
# journald logging and host paths are that container's and the machine running the test is left
# as it was. Inside it the test does what an installer does: makes the data, log and TFTP
# folders, copies compose.yml and .env.example, loads the bundle and runs `docker compose up -d`
# (the reference application's mock fleet; no radio). Then it checks:
#
#   - /api/health through caddy on :8000 answers 200, and the console's page is served;
#   - `ss -ltn` shows docker-proxy's 2375, and gateway-server's 8080, on 127.0.0.1 only, nothing
#     but caddy's :8000 beyond the loopback, and a request to 2375 on the host's own network
#     address is refused;
#   - gateway-server reaches docker-proxy on localhost:2375;
#   - each service logs to journald.
#
# Everything it creates (the host image, its container and its Docker volume) carries the labels
# in NODESCALE_LABELS (default: --label nodescale-test=1) and is removed at the end; --keep leaves
# the container running for a look. Needs a Linux Docker that can run privileged containers.
# Each check's condition is a string check() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034
set -uo pipefail
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bundle="${1:?usage: test_base_on_linux.sh BUNDLE_DIR [--keep]}"
keep="${2:-}"
[ -f "$bundle/images.tar" ] && [ -f "$bundle/manifest.json" ] || { echo "FAIL $bundle is not a release bundle"; exit 2; }
bundle="$(cd "$bundle" && pwd)"
[ "$(uname -s)" = Linux ] || { echo "SKIP: test_base_on_linux.sh needs Linux"; exit 0; }
read -r -a labels <<< "${NODESCALE_LABELS:---label nodescale-test=1}"
name="nodescale-host-${NODESCALE_RUN:-$$}"
image="localhost/nodescale-test-host:latest"
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
inside() { docker exec "$name" bash -c "$1"; }

cleanup() {
  [ "$keep" = --keep ] && { echo "kept $name"; return; }
  docker rm -f "$name" > /dev/null 2>&1
  docker volume rm -f "$name-docker" > /dev/null 2>&1
  docker image rm -f "$image" > /dev/null 2>&1
}
trap cleanup EXIT

docker buildx build --load -q "${labels[@]}" -t "$image" "$DEPLOY/tests/host" > /dev/null \
  || { echo "FAIL the host image did not build"; exit 1; }
docker volume create "${labels[@]}" "$name-docker" > /dev/null
docker run -d --name "$name" --privileged "${labels[@]}" \
  --tmpfs /run --tmpfs /run/lock \
  -v "$name-docker:/var/lib/docker" \
  -v "$bundle:/bundle:ro" -v "$DEPLOY:/src:ro" \
  "$image" > /dev/null || { echo "FAIL the host container did not start"; exit 1; }

deadline=$((SECONDS + 120))
until [ "$(inside 'systemctl is-active docker' 2>/dev/null)" = active ] || (( SECONDS > deadline )); do sleep 2; done
check "the host boots systemd and its Docker daemon" '[ "$(inside "systemctl is-active docker")" = active ]'

# What an installer does.
inside '
set -e
mkdir -p /var/lib/iot-gateway/data /var/log/iot-gateway /srv/tftp /opt/nodescale/wsbrd/config /opt/nodescale/wsbrd/storage /opt/nodescale/wsbrd/backup
chown 1000:1000 /var/lib/iot-gateway/data /var/log/iot-gateway /srv/tftp /opt/nodescale/wsbrd/config /opt/nodescale/wsbrd/storage /opt/nodescale/wsbrd/backup
cp /src/compose.yml /opt/nodescale/compose.yml
cp /src/.env.example /opt/nodescale/.env
docker load -q -i /bundle/images.tar
' > /tmp/install.$$ 2>&1
check "the install steps and the bundle's docker load succeed" '[ $? -eq 0 ] || { cat /tmp/install.$$; false; }'
rm -f /tmp/install.$$
inside 'cd /opt/nodescale && docker compose up -d' > /tmp/up.$$ 2>&1
check "compose.yml starts, unchanged" '[ $? -eq 0 ] || { cat /tmp/up.$$; false; }'
rm -f /tmp/up.$$

deadline=$((SECONDS + 300))
until [ "$(inside 'curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/api/health')" = 200 ] || (( SECONDS > deadline )); do sleep 3; done
check "/api/health through caddy on :8000 answers 200" \
  '[ "$(inside "curl -s -o /dev/null -w %{http_code} http://127.0.0.1:8000/api/health")" = 200 ]'
check "the console's page is served through caddy" 'inside "curl -s http://127.0.0.1:8000/" | grep -qi "<!doctype html"'

listen="$(inside 'ss -ltnH')"
echo "$listen" | awk '{print "     listening: " $4}'
proxy="$(echo "$listen" | awk '$4 ~ /:2375$/ {print $4}')"
check "docker-proxy listens on 2375" '[ -n "$proxy" ]'
check "docker-proxy listens on 127.0.0.1 only" '[ "$(echo "$proxy" | sort -u)" = "127.0.0.1:2375" ]'
check "gateway-server's 8080 is on 127.0.0.1 only" \
  '[ "$(echo "$listen" | awk '"'"'$4 ~ /:8080$/ {print $4}'"'"' | sort -u)" = "127.0.0.1:8080" ]'
# Everything else listens on the loopback: only caddy's :8000 may be reached from the network.
open="$(echo "$listen" | awk '$4 !~ /^(127\.0\.0\.1|\[::1\]):/ && $4 !~ /:8000$/ {print $4}')"
check "nothing but caddy's :8000 listens beyond the loopback" '[ -z "$open" ] || { echo "     also open: $open"; false; }'
addr="$(inside "ip -4 -o addr show scope global | awk '{print \$4}' | cut -d/ -f1 | head -1")"
check "2375 on the host's network address ($addr) is refused" \
  '! inside "curl -s -m 3 -o /dev/null http://$addr:2375/_ping"'
check "gateway-server reaches docker-proxy on localhost:2375" \
  'inside "docker exec gateway-server python -c \"import urllib.request; print(urllib.request.urlopen(\\\"http://localhost:2375/containers/json\\\").status)\"" | grep -qx 200'
for svc in gateway-server caddy docker-proxy; do
  check "$svc logs to journald" '[ -n "$(inside "journalctl -q CONTAINER_NAME=$svc -n 1 --no-pager")" ]'
done
inside 'cd /opt/nodescale && docker compose ps --format "{{.Name}} {{.Image}} {{.Status}}"' | sed 's/^/     /'

echo "test_base_on_linux: $fails failed"
[ "$fails" -eq 0 ]
