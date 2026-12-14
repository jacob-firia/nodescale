#!/bin/sh
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Entrypoint for the mosquitto container: write the broker's two users and what
# each may reach, then run the broker.
#
# The broker listens on the loopback with host networking, so every process on
# the gateway can reach its port; only these two users get in, and nothing
# connects anonymously:
#
#   zigbee2mqtt     reads and writes everything under the base topic.
#   gateway-server  reads everything under the base topic (the device list,
#                   bridge/info, each device's messages) and writes only
#                   Zigbee2MQTT's requests, <base>/bridge/request/#.
#
# So a process without a password can neither read bridge/info, which carries
# the network key, nor send Zigbee2MQTT a request past the gateway's roles.
#
# Settings (environment):
#   ZIGBEE_MQTT_PASSWORD          zigbee2mqtt's password. Required.
#   ZIGBEE_MQTT_GATEWAY_PASSWORD  gateway-server's password. Required.
#   ZIGBEE_BASE_TOPIC             Zigbee2MQTT's base topic. Default zigbee2mqtt.
#
# install.sh --radio zigbee generates both passwords into .env. Without either,
# the broker idles, logging which is missing, rather than run open.
#
# The password file holds only hashes (mosquitto_passwd -U), and both files are
# written to MOSQUITTO_RUN_DIR (compose.zigbee.yml mounts a tmpfs there), owned
# by the broker's user and readable by no other: the broker's own files are only
# in memory, and the passwords on disk only in .env.
#
# The credentials hold while the broker runs. A process that takes 127.0.0.1:1883
# while the broker is down could pose as it to both clients, and the broker cannot
# prove itself to them without TLS.

set -eu

RUN="${MOSQUITTO_RUN_DIR:-/mosquitto/run}"
CONF="${MOSQUITTO_CONF:-/mosquitto/config/mosquitto.conf}"
BASE="${ZIGBEE_BASE_TOPIC:-zigbee2mqtt}"

idle() {
    echo "mosquitto: $1; idle"
    trap 'exit 0' TERM INT
    while :; do
        sleep 3600 &
        wait $! || true
    done
}

missing=""
[ -n "${ZIGBEE_MQTT_PASSWORD:-}" ] || missing="ZIGBEE_MQTT_PASSWORD"
[ -n "${ZIGBEE_MQTT_GATEWAY_PASSWORD:-}" ] || missing="${missing:+$missing and }ZIGBEE_MQTT_GATEWAY_PASSWORD"
[ -z "$missing" ] || idle "$missing not set (.env; install.sh --radio zigbee sets them), and the broker never runs without credentials"
# A password goes into the file as user:password, and gateway-server's into ZIGBEE_MQTT_URL as
# mqtt://gateway-server:<password>@127.0.0.1:1883, so each may hold only characters a URL takes
# as they are.
case "$ZIGBEE_MQTT_PASSWORD$ZIGBEE_MQTT_GATEWAY_PASSWORD" in
    *[!A-Za-z0-9._~-]*) idle "a password holds a character other than letters, digits and . _ ~ -" ;;
esac
# The base topic goes into the ACL file as a topic: letters, digits and _ - . / only.
case "$BASE" in
    '' | *[!A-Za-z0-9_./-]* | /* | */) idle "ZIGBEE_BASE_TOPIC '$BASE' is not a topic of letters, digits, _ - . and inner /" ;;
esac

umask 077
mkdir -p "$RUN"
printf 'zigbee2mqtt:%s\ngateway-server:%s\n' "$ZIGBEE_MQTT_PASSWORD" "$ZIGBEE_MQTT_GATEWAY_PASSWORD" > "$RUN/passwd"
"${MOSQUITTO_PASSWD:-mosquitto_passwd}" -U "$RUN/passwd"
printf 'user zigbee2mqtt\ntopic readwrite %s/#\n\nuser gateway-server\ntopic read %s/#\ntopic write %s/bridge/request/#\n' \
    "$BASE" "$BASE" "$BASE" > "$RUN/acl"
if [ "$(id -u)" = 0 ] && id mosquitto > /dev/null 2>&1; then
    chown -R mosquitto:mosquitto "$RUN"
fi
echo "mosquitto: users zigbee2mqtt and gateway-server, under $BASE/"
exec "${MOSQUITTO:-/usr/sbin/mosquitto}" -c "$CONF"
