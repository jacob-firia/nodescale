#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The border router images start with no radio and no file of the owner's: each says so and
# idles, and Docker never restarts it.
#
#     bash deploy/tests/test_border_routers.sh WISUN_BR_IMAGE OPENTHREAD_IMAGE
#
# Each image runs as compose runs it, with this folder's entrypoint (and, for wisun-br, its
# config folder) mounted over the image's copy and `restart: unless-stopped`, but on Docker's
# default network: no radio needs the host's. Then:
#
#   - with no serial device it logs "no radio device at <path>; idle", and 60 s later it is still
#     running with RestartCount 0; `docker stop` ends it with exit code 0;
#   - the Thread container logs the dev key's warning;
#   - with the device path set to one that exists (/dev/null), the no-device branch is skipped
#     and the daemon is started; wsbrd, privileged as compose runs it, reads its configuration
#     with credentials wsbrd/site-ca.sh made and gets as far as the device;
#   - with a device and no credentials of the network's own, wisun-br names the missing files
#     and idles, and Docker never restarts it;
#   - the wisun-br image holds wsbrd at its pinned version and wisun-br-linux's licence, and no
#     certificate or key of its own, and `wsbrd -DD` reads config/wsbrd.conf with the site CA's
#     credentials and no warning.
#
# Everything it creates carries the labels in NODESCALE_LABELS (default: --label
# nodescale-test=1) and is removed at the end. Its containers are named
# <BR_TEST_PREFIX>-<radio>-<NODESCALE_RUN> (default: br-test-<radio>-<pid>).
# Each check's condition is a string check() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034
set -uo pipefail
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
wisun="${1:?usage: test_border_routers.sh WISUN_BR_IMAGE OPENTHREAD_IMAGE}"
ot="${2:?usage: test_border_routers.sh WISUN_BR_IMAGE OPENTHREAD_IMAGE}"
read -r -a labels <<< "${NODESCALE_LABELS:---label nodescale-test=1}"
run_id="${NODESCALE_RUN:-$$}"
prefix="${BR_TEST_PREFIX:-br-test}"
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
names=()
site="$(mktemp -d)"
cleanup() { [ ${#names[@]} -eq 0 ] || docker rm -f "${names[@]}" > /dev/null 2>&1; rm -rf "$site"; }
trap cleanup EXIT

start() { # start <name> <image> [docker run argument ...] -- [command argument ...]
  local name="$prefix-$1-$run_id" image="$2"; shift 2
  local opts=()
  while [ $# -gt 0 ] && [ "$1" != -- ]; do opts+=("$1"); shift; done
  [ "${1:-}" = -- ] && shift
  names+=("$name")
  docker run -d --name "$name" "${labels[@]}" ${opts[@]+"${opts[@]}"} "$image" "$@" > /dev/null
}
logs() { docker logs "$prefix-$1-$run_id" 2>&1; }
state() { docker inspect --format "$2" "$prefix-$1-$run_id"; }

wsbrd_mounts=(-v "$DEPLOY/wsbrd/entrypoint.sh:/usr/local/bin/entrypoint.sh:ro" -v "$DEPLOY/wsbrd/config:/config:ro")
# A network's own credentials, as install.sh --radio wisun makes them, beside its wsbrd.conf.
mkdir -p "$site/config"
cp "$DEPLOY/wsbrd/config/wsbrd.conf" "$site/config/"
bash "$DEPLOY/wsbrd/site-ca.sh" "$site/config" "$site/ca" > /dev/null || { echo "FAIL site-ca.sh"; exit 1; }
chmod 755 "$site" "$site/config"
site_mounts=(-v "$DEPLOY/wsbrd/entrypoint.sh:/usr/local/bin/entrypoint.sh:ro" -v "$site/config:/config:ro")
ot_mounts=(-v "$DEPLOY/openthread/entrypoint.sh:/usr/local/bin/entrypoint.sh:ro"
  -v "$DEPLOY/openthread/rcp-reset.sh:/usr/local/bin/rcp-reset.sh:ro")

# No radio, as compose starts them.
start wsbrd-idle "$wisun" --restart unless-stopped "${wsbrd_mounts[@]}" -- -F /config/wsbrd.conf
start ot-idle "$ot" --restart unless-stopped "${ot_mounts[@]}" -e OT_RCP_RESET=0
# A device that exists, so the daemon starts (and then fails on a file that is no radio).
start wsbrd-dev "$wisun" --privileged "${site_mounts[@]}" -- -F /config/wsbrd.conf -o uart_device=/dev/null
# A device, and no credentials of the network's own.
start wsbrd-nocreds "$wisun" --restart unless-stopped --privileged "${wsbrd_mounts[@]}" -- -F /config/wsbrd.conf -o uart_device=/dev/null
start ot-dev "$ot" "${ot_mounts[@]}" -e OT_RCP_RESET=0 -e "OT_RADIO_URL=spinel+hdlc+uart:///dev/null?uart-baudrate=460800"

sleep 60

check "wisun-br with no radio: says so and idles" 'logs wsbrd-idle | grep -qx "wsbrd-entrypoint: no radio device at /dev/ttyACM0; idle"'
check "wisun-br with no radio: running after 60 s, RestartCount 0" \
  '[ "$(state wsbrd-idle "{{.State.Status}} {{.RestartCount}}")" = "running 0" ]'
check "openthread with no radio: says so and idles" 'logs ot-idle | grep -qx "openthread-entrypoint: no radio device at /dev/ttyAMA0; idle"'
check "openthread with no radio: running after 60 s, RestartCount 0" \
  '[ "$(state ot-idle "{{.State.Status}} {{.RestartCount}}")" = "running 0" ]'
check "openthread warns that it would form with the dev key" \
  'logs ot-idle | grep -q "WARNING: OT_NETWORK_KEY is not set; using the insecure dev default OT_DEV_NETWORK_KEY"'
check "openthread never logs the key itself" '! logs ot-idle | grep -q 6ba0785efbf6c9a9156e2d153ba2faab'

check "wisun-br with a device: the no-device branch is skipped and wsbrd starts" \
  'logs wsbrd-dev | grep -q "^Starting wsbrd in background" && ! logs wsbrd-dev | grep -q "; idle"'
check "wisun-br with a device and no credentials: names them and idles, RestartCount 0" \
  'logs wsbrd-nocreds | grep -q "no br_key.pem br_cert.pem ca_cert.pem in /config: the network has no credentials of its own" &&
   ! logs wsbrd-nocreds | grep -q "^Starting wsbrd" && [ "$(state wsbrd-nocreds "{{.State.Status}} {{.RestartCount}}")" = "running 0" ]'
check "wsbrd reads its configuration with the site CA's credentials and opens the device" \
  'logs wsbrd-dev | grep -q "^Silicon Labs Wi-SUN border router v" && logs wsbrd-dev | grep -q "^/dev/null: tcgetattr"'
check "openthread with a device: the no-device branch is skipped and ot-daemon starts" \
  'logs ot-dev | grep -q "starting ot-daemon on wpan0 (spinel+hdlc+uart:///dev/null" && ! logs ot-dev | grep -q "; idle"'

for c in wsbrd-idle ot-idle wsbrd-nocreds; do
  docker stop -t 10 "$prefix-$c-$run_id" > /dev/null
  check "$c: docker stop ends it with exit code 0" '[ "$(state "$c" "{{.State.ExitCode}}")" = 0 ]'
done

pinned="$(sed -n 's/^ARG WSBRD_TAG=v//p' "$DEPLOY/wsbrd/Dockerfile")"
# Privileged, as compose runs it: wsbrd's file capabilities exceed Docker's default set.
version="$(docker run --rm --privileged "${labels[@]}" --entrypoint wsbrd "$wisun" --version 2>&1 | head -n 1)"
check "wsbrd is the pinned v$pinned ($version)" '[[ "$version" == *"v$pinned"* ]]'
check "the image holds wisun-br-linux's licence, and no certificate or key of its own" \
  'docker run --rm "${labels[@]}" --entrypoint sh "$wisun" -c "test -s /usr/local/share/doc/wsbrd/LICENSE && test -z \"\$(find /usr/local /config /var/lib/wsbrd -name \"*.pem\" -o -name \"*.key\" 2> /dev/null)\""'
# -DD: delete the (image's empty) storage and exit, after reading the config: wsbrd's dry run.
dry="$(docker run --rm --privileged "${labels[@]}" -v "$site/config:/config:ro" --entrypoint wsbrd "$wisun" \
  -DD -F /config/wsbrd.conf -o key=/config/br_key.pem -o certificate=/config/br_cert.pem -o authority=/config/ca_cert.pem 2>&1)"
dry_status=$?
check "wsbrd -DD reads config/wsbrd.conf and the site CA's credentials, exits 0, with no warning" \
  '[ "$dry_status" = 0 ] && ! grep -qi warning <<< "$dry" || { echo "$dry" | head -5; false; }'

echo "test_border_routers: $fails failed"
[ "$fails" -eq 0 ]
