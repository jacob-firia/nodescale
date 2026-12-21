#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# `nodescale-gateway radio` against a stand-in docker and nodescale-radio: it stops only the
# running services that hold the radio's UART, runs the tool with its arguments, and starts those
# services again whether the tool succeeded or not.
#
#     bash deploy/tests/test_radio_command.sh
# Each check's condition is a string expect() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034
set -uo pipefail
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CMD="$DEPLOY/host/nodescale-gateway"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
fails=0
ok() { echo "  ok: $*"; }
bad() { echo "FAIL: $*"; fails=$((fails + 1)); }
expect() { if eval "$2"; then ok "$1"; else bad "$1"; sed 's/^/      | /' "$TMP/log"; fi; }

mkdir -p "$TMP/gw" "$TMP/bin"
touch "$TMP/gw/.env"
cat > "$TMP/bin/docker" <<'STUB'
#!/usr/bin/env bash
# docker compose --ansi never --project-directory D <verb> ...
shift 5
case "$1" in
    ps) cat "$RADIO_TEST/running" ;;
    *) echo "docker $*" >> "$RADIO_TEST/log"
       [ "$*" != "stop openthread" ] || [ ! -e "$RADIO_TEST/slow" ] || sleep 1 ;;
esac
STUB
cat > "$TMP/bin/nodescale-radio" <<'STUB'
#!/usr/bin/env bash
echo "radio $*" >> "$RADIO_TEST/log"
# A signal to the command, as Ctrl-C or a dropped SSH session sends it.
# Ctrl-C goes to the tool as well, which it ends.
if [ -s "$RADIO_TEST/signal" ]; then
    sig="$(cat "$RADIO_TEST/signal")"
    kill -"$sig" "$PPID"
    [ "$sig" != INT ] || { trap - INT; kill -INT $$; }
    sleep 0.2
fi
exit "$(cat "$RADIO_TEST/rc")"
STUB
chmod +x "$TMP/bin/docker" "$TMP/bin/nodescale-radio"
export RADIO_TEST="$TMP" NODESCALE_DIR="$TMP/gw" NODESCALE_RADIO="$TMP/bin/nodescale-radio"
PATH="$TMP/bin:$PATH"

run() { # run <running services, one per line> <tool rc> <args...>
    printf '%s\n' "$1" > "$TMP/running"; echo "$2" > "$TMP/rc"; shift 2
    : > "$TMP/log"
    "$CMD" radio "$@" 2> "$TMP/err"; RC=$?
    LOG="$(cat "$TMP/log")"
}

run $'wisun-br\nopenthread\ncaddy' 0 flash subghz /x.gbl
expect "subghz stops wisun-br only, runs the tool, starts it again" \
    '[ $RC = 0 ] && [ "$LOG" = $'"'"'docker stop wisun-br\nradio flash subghz /x.gbl\ndocker start wisun-br'"'"' ]'

run $'openthread\nzigbee2mqtt' 1 probe 2p4ghz
expect "2p4ghz stops openthread and zigbee2mqtt, and starts them again after a failure" \
    '[ $RC = 1 ] && [ "$LOG" = $'"'"'docker stop openthread\ndocker stop zigbee2mqtt\nradio probe 2p4ghz\ndocker start openthread\ndocker start zigbee2mqtt'"'"' ]'

run $'openthread\nwisun-br' 0 convert --relay r.gbl
expect "convert stops every radio service that runs, and only those" \
    '[ $RC = 0 ] && [ "$LOG" = $'"'"'docker stop wisun-br\ndocker stop openthread\nradio convert --relay r.gbl\ndocker start wisun-br\ndocker start openthread'"'"' ]'

for sig in INT HUP TERM; do
    echo "$sig" > "$TMP/signal"
    run 'wisun-br' 1 flash subghz /x.gbl
    expect "$sig during the flash: wisun-br still starts again" \
        '[ $RC != 0 ] && [ "$LOG" = $'"'"'docker stop wisun-br\nradio flash subghz /x.gbl\ndocker start wisun-br'"'"' ]'
done
: > "$TMP/signal"

# Ctrl-C while the second service stops: the first is started again, and the tool not run.
printf 'wisun-br\nopenthread\n' > "$TMP/running"; echo 0 > "$TMP/rc"; : > "$TMP/log"; touch "$TMP/slow"
set -m   # else a background job starts with SIGINT ignored
"$CMD" radio convert --relay r.gbl 2> /dev/null &
pid=$!
set +m
sleep 0.4; kill -INT "$pid"; wait "$pid"; RC=$?
rm -f "$TMP/slow"; LOG="$(cat "$TMP/log")"
expect "Ctrl-C while stopping: no tool, and both services start again" \
    '[ $RC != 0 ] && [ "$LOG" = $'"'"'docker stop wisun-br\ndocker stop openthread\ndocker start wisun-br\ndocker start openthread'"'"' ]'

# A dropped SSH session with no terminal: stderr is a pipe no one reads.
printf 'wisun-br\n' > "$TMP/running"; : > "$TMP/log"
{ "$CMD" radio flash subghz /x.gbl 2>&1 > /dev/null; echo $? > "$TMP/piperc"; } | true
LOG="$(cat "$TMP/log")"
expect "a closed stderr pipe: wisun-br still starts again" \
    '[ "$(cat "$TMP/piperc")" = 0 ] && [ "$LOG" = $'"'"'docker stop wisun-br\nradio flash subghz /x.gbl\ndocker start wisun-br'"'"' ]'

run '' 0 flash
expect "a missing radio is usage, and nothing is stopped" '[ $RC = 2 ] && [ -z "$LOG" ]'
run '' 0 flash lora /x.gbl
expect "an unknown radio is usage" '[ $RC = 2 ] && [ -z "$LOG" ]'

if [ "$fails" = 0 ]; then echo "test_radio_command: all passed"; else echo "test_radio_command: $fails failed"; exit 1; fi
