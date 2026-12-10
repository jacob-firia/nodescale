#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Pulse the Thread RCP's reset line: drive it low, hold, release.
#
# The rev A mesh HAT wires the RCP's active-low RESETn to Pi GPIO23 (header
# pin 16) with a 10k pull-up, and its BOOT pin to GPIO25 (header pin 22) with a
# 10k pull-down. So a reset is: drive GPIO23 low for a moment, then let go — the
# pull-up brings it back high and the RCP boots. GPIO25 is never driven: its
# pull-down already holds it low, which is "boot the application, not the
# bootloader", and driving it could only get that wrong.
#
# OpenThread's UART radio URL has no reset-line option (only its SPI form does),
# so nothing else resets the RCP. The container entrypoint runs this before
# ot-daemon starts, which makes a container restart a hardware reset too.
#
# Works with libgpiod v2 (Debian 13: `gpioset -t`) and v1 (Debian 12 and older:
# `gpiofind` + `gpioset --mode=time`). Lines are found by name ("GPIO23"), which
# the Pi kernels give the 40-pin header lines, so the chip number (gpiochip0 on
# a current Pi 5 kernel, gpiochip4 on an older one) never has to be known.
#
# Usage:
#   rcp-reset.sh               # pulse GPIO23 for 100 ms, then wait 500 ms
#   rcp-reset.sh --dry-run     # print what would run; touch nothing
#   RCP_RESET_LINE=GPIO23 RCP_RESET_HOLD_MS=100 RCP_RESET_SETTLE_MS=500 rcp-reset.sh
#
# Safe to run repeatedly: a pulse is a pulse. Exits non-zero if the line cannot
# be driven, so a caller can tell "reset" from "could not reset".

set -euo pipefail

LINE="${RCP_RESET_LINE:-GPIO23}"
HOLD_MS="${RCP_RESET_HOLD_MS:-100}"
SETTLE_MS="${RCP_RESET_SETTLE_MS:-500}"
DRY_RUN=0

for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        -h|--help) sed -n '2,27p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "rcp-reset: unknown argument '$arg'" >&2; exit 2 ;;
    esac
done

case "$HOLD_MS$SETTLE_MS" in
    *[!0-9]*) echo "rcp-reset: RCP_RESET_HOLD_MS and RCP_RESET_SETTLE_MS must be whole milliseconds" >&2; exit 2 ;;
esac

run() {
    if [ "$DRY_RUN" = 1 ]; then
        echo "dry-run: $*"
    else
        "$@"
    fi
}

ms_to_s() {
    # 100 -> 0.100, for sleep(1), which takes fractional seconds on Linux.
    printf '%d.%03d' "$(($1 / 1000))" "$(($1 % 1000))"
}

if ! command -v gpioset > /dev/null 2>&1; then
    if [ "$DRY_RUN" = 0 ]; then
        echo "rcp-reset: gpioset not found (install the gpiod package)" >&2
        exit 1
    fi
    echo "rcp-reset: gpioset not found; showing the libgpiod v2 form"
    gpiod_major=2
elif gpioset --version 2>/dev/null | grep -q 'v1\.'; then
    gpiod_major=1
else
    # libgpiod v2 prints "gpioset (libgpiod) v2.x".
    gpiod_major=2
fi

if [ "$gpiod_major" = 1 ]; then
    # v1 addresses a line by chip + offset; gpiofind maps the name to both.
    if ! chip_offset="$(gpiofind "$LINE")"; then
        echo "rcp-reset: no GPIO line named $LINE (is this a Raspberry Pi with the mesh HAT?)" >&2
        exit 1
    fi
    read -r chip offset <<< "$chip_offset"
    echo "rcp-reset: pulsing $LINE ($chip line $offset) low for ${HOLD_MS} ms"
    run gpioset --mode=time --usec="$((HOLD_MS * 1000))" "$chip" "${offset}=0"
else
    # v2: drive low, toggle (to high) after HOLD_MS, then exit on the 0 period.
    # Exiting releases the line; the board pull-up holds it high from there.
    echo "rcp-reset: pulsing $LINE low for ${HOLD_MS} ms"
    run gpioset --toggle "${HOLD_MS}ms,0" "${LINE}=0"
fi

run sleep "$(ms_to_s "$SETTLE_MS")"
echo "rcp-reset: done"
