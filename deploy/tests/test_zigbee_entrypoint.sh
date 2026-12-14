#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# zigbee/entrypoint.sh against a stand-in for Zigbee2MQTT's own entrypoint, under a POSIX sh
# (the Zigbee2MQTT image has no bash): it idles unless the radio file says PROTOCOL=zigbee or
# the coordinator is missing, seeds the configuration once, and hands the radio file's and the
# environment's settings to Zigbee2MQTT as its ZIGBEE2MQTT_CONFIG_* overrides.
#
#     bash deploy/tests/test_zigbee_entrypoint.sh
#
# SH names the shell to run it under (default: busybox sh where there is one, else sh).
# shellcheck disable=SC2016,SC2034
set -uo pipefail
TESTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENTRYPOINT="$(dirname "$TESTS")/zigbee/entrypoint.sh"
SEED="$(dirname "$TESTS")/zigbee/configuration.yaml"
if [ -z "${SH:-}" ]; then
    if command -v busybox > /dev/null 2>&1; then SH="busybox sh"; else SH="sh"; fi
fi
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# case_dir <name>: a fresh folder with a radio folder, a data folder, a coordinator device and
# the stand-in, which records its arguments and the overrides it was given, then exits.
case_dir() {
    D="$TMP/$1"
    mkdir -p "$D/radio" "$D/data"
    : > "$D/ttyACM0"
    cat > "$D/z2m" << EOF
#!/bin/sh
echo "\$*" > "$D/args"
env | grep '^ZIGBEE2MQTT_CONFIG_' | sort > "$D/overrides"
EOF
    chmod +x "$D/z2m"
}
# run <seconds> [VAR=value ...]: the entrypoint in the current case's folder; sets out and code.
run() {
    local secs="$1"
    shift
    # shellcheck disable=SC2086
    out="$(env -i PATH="$PATH" RADIO_DIR="$D/radio" ZIGBEE2MQTT_DATA="$D/data" ZIGBEE_SEED_CONFIG="$SEED" \
        ZIGBEE2MQTT_ENTRYPOINT="$D/z2m" ZIGBEE_SERIAL_PORT="$D/ttyACM0" "$@" \
        "$TESTS/run_timeout.sh" "$secs" $SH "$ENTRYPOINT" 2>&1)"
    code=$?
}
override() { sed -n "s/^ZIGBEE2MQTT_CONFIG_$1=//p" "$D/overrides"; }

case_dir no-file
run 2 RADIO=2p4ghz
check "no radio file: idles, as off, and never starts Zigbee2MQTT" \
    '[ "$code" = 124 ] && grep -qx "zigbee: radio 2p4ghz runs '"'off'"', not zigbee; idle" <<< "$out" && [ ! -e "$D/args" ]'

case_dir thread
printf 'PROTOCOL=thread\nCHANNEL=20\n' > "$D/radio/2p4ghz.conf"
run 2 RADIO=2p4ghz
check "the radio runs Thread: idles, holding no serial port" \
    '[ "$code" = 124 ] && grep -q "runs '"'thread'"', not zigbee; idle" <<< "$out" && [ ! -e "$D/args" ]'

case_dir no-device
printf 'PROTOCOL=zigbee\n' > "$D/radio/2p4ghz.conf"
rm "$D/ttyACM0"
run 2 RADIO=2p4ghz
check "no coordinator at the port: idles, saying where it looked" \
    '[ "$code" = 124 ] && grep -qx "zigbee: no radio device at $D/ttyACM0; idle" <<< "$out" && [ ! -e "$D/args" ]'

case_dir zigbee
printf '# the 2.4 GHz radio\r\nPROTOCOL=thread\nPROTOCOL=zigbee\r\nCHANNEL=15\nCHANNEL=20\nTX_POWER=8\nnot a setting\n' > "$D/radio/2p4ghz.conf"
run 5 RADIO=2p4ghz
check "PROTOCOL=zigbee: runs Zigbee2MQTT through its own entrypoint" \
    '[ "$code" = 0 ] && [ "$(cat "$D/args")" = "/sbin/tini -- node index.js" ]'
check "the configuration is seeded from the overlay's" 'cmp -s "$SEED" "$D/data/configuration.yaml" && grep -q "seeded" <<< "$out"'
check "the last CHANNEL and TX_POWER win, with carriage returns and comments ignored" \
    '[ "$(override ADVANCED_CHANNEL)" = 20 ] && [ "$(override ADVANCED_TRANSMIT_POWER)" = 8 ]'
check "the defaults: an ember coordinator at 115200 baud, no flow control, base topic zigbee2mqtt" \
    '[ "$(override SERIAL_PORT)" = "$D/ttyACM0" ] && [ "$(override SERIAL_ADAPTER)" = ember ] &&
     [ "$(override SERIAL_BAUDRATE)" = 115200 ] && [ "$(override SERIAL_RTSCTS)" = false ] &&
     [ "$(override MQTT_BASE_TOPIC)" = zigbee2mqtt ]'
echo "network_key: [1, 2, 3]" >> "$D/data/configuration.yaml"
run 5 RADIO=2p4ghz ZIGBEE_ADAPTER=zstack ZIGBEE_BAUD=460800 ZIGBEE_RTSCTS=true ZIGBEE_BASE_TOPIC=site/zigbee
check "a configuration already there is Zigbee2MQTT's own, never seeded again" \
    '[ "$code" = 0 ] && grep -q "network_key: \[1, 2, 3\]" "$D/data/configuration.yaml" && ! grep -q "seeded" <<< "$out"'
check "the settings reach Zigbee2MQTT" \
    '[ "$(override SERIAL_ADAPTER)" = zstack ] && [ "$(override SERIAL_BAUDRATE)" = 460800 ] &&
     [ "$(override SERIAL_RTSCTS)" = true ] && [ "$(override MQTT_BASE_TOPIC)" = site/zigbee ]'

case_dir literal
printf 'PROTOCOL=zigbee\nCHANNEL=$(touch %s/ran)\n' "$D" > "$D/radio/2p4ghz.conf"
run 5 RADIO=2p4ghz
check "a value is taken literally, never run" '[ ! -e "$D/ran" ] && [ "$(override ADVANCED_CHANNEL)" = "\$(touch $D/ran)" ]'

case_dir host-dev
printf 'PROTOCOL=zigbee\n' > "$D/radio/2p4ghz.conf"
mkdir -p "$D/host/serial/by-id" && : > "$D/host/ttyUSB0" && ln -s ../../ttyUSB0 "$D/host/serial/by-id/usb-Example_Coordinator-if00"
run 5 RADIO=2p4ghz ZIGBEE_HOST_DEV="$D/host" ZIGBEE_SERIAL_PORT=/dev/serial/by-id/usb-Example_Coordinator-if00
check "a port under /dev is opened in the host's /dev as mounted, by-id names included" \
    '[ "$code" = 0 ] && [ "$(override SERIAL_PORT)" = "$D/host/serial/by-id/usb-Example_Coordinator-if00" ]'
rm "$D/args"
run 2 RADIO=2p4ghz ZIGBEE_HOST_DEV="$D/host" ZIGBEE_SERIAL_PORT=/dev/ttyACM0
check "and a port missing there idles, named as the host names it" \
    '[ "$code" = 124 ] && grep -qx "zigbee: no radio device at /dev/ttyACM0; idle" <<< "$out" && [ ! -e "$D/args" ]'

case_dir no-radio
printf 'PROTOCOL=off\nCHANNEL=11\n' > "$D/radio/2p4ghz.conf"
run 5
check "RADIO unset: reads no file and runs on its own settings" \
    '[ "$code" = 0 ] && [ -e "$D/args" ] && [ -z "$(override ADVANCED_CHANNEL)" ]'

echo "test_zigbee_entrypoint: $fails failed"
[ "$fails" -eq 0 ]
