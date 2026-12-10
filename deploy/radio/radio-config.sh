#!/bin/bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# radio-config.sh: read a radio's configuration, for the radio services'
# entrypoints. Sourced, not run.
#
# A gateway with more than one radio names each by band, for example `subghz`
# and `2p4ghz`. Each has one file, /radio/<radio>.conf, that says which
# protocol the radio runs and with what settings. gateway-server writes the
# files (its settings API, RADIO_DIR), so the radio folder is its own and holds
# the files only; this script is mounted into the radio services from outside
# that folder, out of gateway-server's reach:
#
#   PROTOCOL=wisun
#   NETWORK_NAME=NodeScale
#
# One KEY=VALUE per line; blank lines and lines starting with # are ignored.
# Values are taken literally, never evaluated, so nothing in the file can run.
# PROTOCOL is `off` or a protocol the radio supports, such as `wisun` or
# `thread`. A missing file is `off`. ANTENNA is the radio's own, not a
# protocol's: `internal` (the default) or `external`.
#
# Each protocol has its own radio service (wisun-br, openthread), and each
# service runs only while its radio's PROTOCOL names it; otherwise it idles,
# holding no UART, so a radio is driven by exactly one service. A change takes
# effect when the service restarts. A service is given its radio's name in
# RADIO; with RADIO unset, it reads no file and runs on its own settings.
#
# radio_config_load <file> sets RADIO_<KEY> for every key in the file, and
# RADIO_PROTOCOL (default off). radio_idle <reason> parks the service.

radio_config_load() {
    local file="$1" line key value
    # shellcheck disable=SC2034  # read by the entrypoint that sources this
    RADIO_PROTOCOL=off
    [ -f "$file" ] || return 0
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line%$'\r'}"
        case "$line" in
            '' | '#'*) continue ;;
        esac
        key="${line%%=*}"
        value="${line#*=}"
        if [ "$key" = "$line" ] || ! [[ "$key" =~ ^[A-Z][A-Z0-9_]*$ ]]; then
            echo "radio-config: ignoring malformed line in $file: $line" >&2
            continue
        fi
        printf -v "RADIO_$key" '%s' "$value"
    done < "$file"
}

# Park the service without touching the radio, until it is stopped. A restart
# reads the file again.
radio_idle() {
    echo "radio-config: $1; idle"
    trap 'exit 0' TERM INT
    while :; do
        sleep 3600 &
        wait $! || true
    done
}
