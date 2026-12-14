#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# zigbee/mosquitto-entrypoint.sh against stand-ins for mosquitto_passwd and mosquitto, under a
# POSIX sh (the Mosquitto image has no bash): it idles without both passwords, writes the two
# users and their topics, hashes the password file in place, keeps both files to their owner, and
# refuses a base topic or a password that would break the files it writes.
#
#     bash deploy/tests/test_mosquitto_entrypoint.sh
#
# SH names the shell to run it under (default: busybox sh where there is one, else sh).
# shellcheck disable=SC2016
set -uo pipefail
TESTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENTRYPOINT="$(dirname "$TESTS")/zigbee/mosquitto-entrypoint.sh"
CONF="$(dirname "$TESTS")/zigbee/mosquitto.conf"
if [ -z "${SH:-}" ]; then
    if command -v busybox > /dev/null 2>&1; then SH="busybox sh"; else SH="sh"; fi
fi
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# Made-up passwords, of the form install.sh generates.
ZPW=0123456789abcdef0123456789abcdef0123456789abcdef
GPW=fedcba9876543210fedcba9876543210fedcba9876543210

# case_dir <name>: a fresh folder with stand-ins that record what they were given. The
# mosquitto_passwd stand-in replaces each password with "HASHED", as -U hashes in place.
case_dir() {
    D="$TMP/$1"
    mkdir -p "$D"
    cat > "$D/passwd-tool" << EOF
#!/bin/sh
echo "\$*" > "$D/passwd-args"
sed 's/:.*/:HASHED/' "\$2" > "\$2.new" && mv "\$2.new" "\$2"
EOF
    cat > "$D/broker" << EOF
#!/bin/sh
echo "\$*" > "$D/broker-args"
EOF
    chmod +x "$D/passwd-tool" "$D/broker"
}
# run <seconds> [VAR=value ...]: the entrypoint in the current case's folder; sets out and code.
run() {
    local secs="$1"
    shift
    # shellcheck disable=SC2086
    out="$(env -i PATH="$PATH" MOSQUITTO_RUN_DIR="$D/run" MOSQUITTO_CONF="$CONF" \
        MOSQUITTO_PASSWD="$D/passwd-tool" MOSQUITTO="$D/broker" "$@" \
        "$TESTS/run_timeout.sh" "$secs" $SH "$ENTRYPOINT" 2>&1)"
    code=$?
}
mode() { stat -c %a "$1" 2> /dev/null || stat -f %Lp "$1"; }

case_dir none
run 2
check "no passwords: idles naming both, and never starts the broker" \
    '[ "$code" = 124 ] && grep -q "ZIGBEE_MQTT_PASSWORD and ZIGBEE_MQTT_GATEWAY_PASSWORD not set" <<< "$out" &&
     grep -q "; idle$" <<< "$out" && [ ! -e "$D/broker-args" ] && [ ! -e "$D/run/passwd" ]'

case_dir one
run 2 ZIGBEE_MQTT_PASSWORD="$ZPW"
check "one password: idles naming the other" \
    '[ "$code" = 124 ] && grep -q "^mosquitto: ZIGBEE_MQTT_GATEWAY_PASSWORD not set" <<< "$out" && [ ! -e "$D/broker-args" ]'

case_dir both
run 5 ZIGBEE_MQTT_PASSWORD="$ZPW" ZIGBEE_MQTT_GATEWAY_PASSWORD="$GPW"
check "both passwords: runs the broker on its configuration" \
    '[ "$code" = 0 ] && [ "$(cat "$D/broker-args")" = "-c $CONF" ]'
check "the password file names the two users and is hashed in place (-U)" \
    '[ "$(cat "$D/run/passwd")" = "$(printf "zigbee2mqtt:HASHED\ngateway-server:HASHED")" ] &&
     [ "$(cat "$D/passwd-args")" = "-U $D/run/passwd" ]'
check "no password is left in the files or the log" \
    '! grep -rq -e "$ZPW" -e "$GPW" "$D/run" && ! grep -q -e "$ZPW" -e "$GPW" <<< "$out"'
check "the ACL: zigbee2mqtt reads and writes the base topic; gateway-server reads it and writes only requests" \
    '[ "$(cat "$D/run/acl")" = "$(printf "user zigbee2mqtt\ntopic readwrite zigbee2mqtt/#\n\nuser gateway-server\ntopic read zigbee2mqtt/#\ntopic write zigbee2mqtt/bridge/request/#")" ]'
check "both files and their folder are readable by their owner only" \
    '[ "$(mode "$D/run")" = 700 ] && [ "$(mode "$D/run/passwd")" = 600 ] && [ "$(mode "$D/run/acl")" = 600 ]'
check "the configuration takes no anonymous client and reads both files" \
    'grep -qx "allow_anonymous false" "$CONF" && grep -qx "password_file /mosquitto/run/passwd" "$CONF" &&
     grep -qx "acl_file /mosquitto/run/acl" "$CONF" && grep -qx "listener 1883 127.0.0.1" "$CONF"'

case_dir base
run 5 ZIGBEE_MQTT_PASSWORD="$ZPW" ZIGBEE_MQTT_GATEWAY_PASSWORD="$GPW" ZIGBEE_BASE_TOPIC=site/zigbee
check "the base topic comes from ZIGBEE_BASE_TOPIC" \
    '[ "$code" = 0 ] && grep -qx "topic write site/zigbee/bridge/request/#" "$D/run/acl" &&
     grep -qx "topic readwrite site/zigbee/#" "$D/run/acl"'

for bad in 'zigbee/#' 'a+b' 'two words' '/zigbee' 'zigbee/'; do
    case_dir "bad-base-$RANDOM"
    run 2 ZIGBEE_MQTT_PASSWORD="$ZPW" ZIGBEE_MQTT_GATEWAY_PASSWORD="$GPW" ZIGBEE_BASE_TOPIC="$bad"
    check "base topic '$bad': idles, writing no ACL" \
        '[ "$code" = 124 ] && grep -q "is not a topic" <<< "$out" && [ ! -e "$D/run/acl" ] && [ ! -e "$D/broker-args" ]'
done

for bad in 'a:b' 'a@b' 'a/b' 'a#b' 'a%41' 'a b'; do
    case_dir "bad-password-$RANDOM"
    run 2 ZIGBEE_MQTT_PASSWORD="$ZPW" ZIGBEE_MQTT_GATEWAY_PASSWORD="$bad"
    check "password '$bad': idles, since it would break its line or the gateway's URL" \
        '[ "$code" = 124 ] && grep -q "a password holds a character other than" <<< "$out" && [ ! -e "$D/run/passwd" ]'
done

echo "test_mosquitto_entrypoint: $fails failed"
[ "$fails" -eq 0 ]
