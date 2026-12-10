#!/bin/bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Functional test for the wsbrd entrypoint's DBG filter.
#
# Sources the real filter out of wsbrd/entrypoint.sh — filter_dbg plus the
# flood-coalescing state and flush_flood it calls — so the test exercises the
# shipped code, not a copy, and asserts:
#   1. "[DBG ..." lines PASS by default (forensics depends on them).
#   2. Non-DBG lines always pass through unchanged.
#   3. Creating the quiet flag file suppresses DBG lines — LIVE, i.e. the
#      flag is honoured mid-stream without restarting the filter.
#   4. The ipv6 forwarding flood line is tallied: one summary per
#      FLOOD_COALESCE occurrences however busy the log, the remainder at EOF.

set -euo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
ENTRYPOINT="$( dirname "$SCRIPT_DIR" )/wsbrd/entrypoint.sh"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

FAILURES=0
fail() { echo "FAIL: $*"; FAILURES=$((FAILURES + 1)); }
pass() { echo "  ok: $*"; }

# Extract filter_dbg from the entrypoint together with what it depends on:
# the flood-coalescing state (FLOOD_LINE, FLOOD_COALESCE, FLOOD_N) and
# flush_flood, all defined just above it. Taking filter_dbg alone leaves
# FLOOD_LINE unbound under `set -u`.
awk '/^FLOOD_LINE=/ { keep = 1 }
     keep { print }
     keep && /^filter_dbg\(\) \{/ { in_filter = 1 }
     in_filter && /^}/ { exit }' "$ENTRYPOINT" > "$TMP/filter.sh"
if ! grep -q 'while IFS= read -r line' "$TMP/filter.sh" || ! grep -q '^flush_flood() {' "$TMP/filter.sh"; then
    fail "could not extract filter_dbg from $ENTRYPOINT"
    echo "1 FAILURE(S)"; exit 1
fi

# shellcheck disable=SC1091
source "$TMP/filter.sh"
QUIET_FLAG_FILE="$TMP/quiet-logs"   # test stand-in for /config/quiet-logs

# --- 1+2: default passes everything, DBG included ---
OUT="$(printf '%s\n' \
    '[INFO ]: wsbrd v2.7' \
    '[DBG ]: 15:29:04.264: [mpl] drop message' \
    'plain line' \
    '[DBG ]: [rout] flood line' | filter_dbg)"
EXPECTED='[INFO ]: wsbrd v2.7
[DBG ]: 15:29:04.264: [mpl] drop message
plain line
[DBG ]: [rout] flood line'
if [ "$OUT" = "$EXPECTED" ]; then
    pass "DBG lines pass by default, everything unchanged"
else
    fail "default passthrough wrong"
    diff <(printf '%s\n' "$EXPECTED") <(printf '%s\n' "$OUT") || true
fi

# --- 3: quiet flag suppresses DBG, mid-stream ---
# Drive one long-lived filter over a FIFO and use pass-through sync markers
# to know when each line has been processed, so the flag flips at a
# deterministic point in the stream (no producer/consumer race).
FIFO="$TMP/fifo"
OUTF="$TMP/out"
mkfifo "$FIFO"
filter_dbg < "$FIFO" > "$OUTF" &
FILTER_PID=$!
exec 3> "$FIFO"

wait_for_marker() {
    local tries=0
    until grep -q "$1" "$OUTF" 2>/dev/null; do
        tries=$((tries + 1))
        if [ "$tries" -gt 100 ]; then
            fail "timed out waiting for marker $1"
            return 1
        fi
        sleep 0.05
    done
}

printf '%s\n' '[DBG ]: before flag' >&3
printf '%s\n' 'sync-pre' >&3
wait_for_marker 'sync-pre'          # before-flag DBG line definitely processed
touch "$QUIET_FLAG_FILE"
printf '%s\n' '[DBG ]: after flag' >&3
printf '%s\n' 'sync-post' >&3
wait_for_marker 'sync-post'
rm -f "$QUIET_FLAG_FILE"

exec 3>&-
wait "$FILTER_PID" || true

EXPECTED='[DBG ]: before flag
sync-pre
sync-post'
if [ "$(cat "$OUTF")" = "$EXPECTED" ]; then
    pass "quiet flag suppresses DBG live (no restart)"
else
    fail "live toggle behaviour wrong"
    diff <(printf '%s\n' "$EXPECTED") "$OUTF" || true
fi

# --- 4: the ipv6 flood is tallied by count, interleaved or not ---
{
    for i in $(seq 1 120); do
        printf '%s\n' "$FLOOD_LINE"
        [ $((i % 40)) -eq 0 ] && printf '%s\n' "real line $i"
    done
} | filter_dbg > "$TMP/flood.out"
EXPECTED="real line 40
$FLOOD_LINE (x50)
real line 80
$FLOOD_LINE (x50)
real line 120
$FLOOD_LINE (x20)"
if [ "$(cat "$TMP/flood.out")" = "$EXPECTED" ]; then
    pass "flood line tallied per $FLOOD_COALESCE, remainder flushed at EOF, real lines intact"
else
    fail "flood coalescing wrong"
    diff <(printf '%s\n' "$EXPECTED") "$TMP/flood.out" || true
fi

echo
if [ "$FAILURES" -eq 0 ]; then
    echo "ALL PASS"
else
    echo "$FAILURES FAILURE(S)"
    exit 1
fi
