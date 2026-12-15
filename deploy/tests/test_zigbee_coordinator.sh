#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# `nodescale-gateway zigbee-coordinator` against a stub docker: what udev's rule runs each time the
# Zigbee coordinator appears. It starts zigbee2mqtt when it is not running, restarts it when the
# device it holds is not the coordinator's now (a replug), leaves it alone when it runs on the
# coordinator, does nothing without a container or a coordinator, and tries a start Docker
# refuses again, since at boot Docker may still be starting its containers.
#
#     bash deploy/tests/test_zigbee_coordinator.sh
#
# shellcheck disable=SC2016
set -uo pipefail
TESTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GW="$(dirname "$TESTS")/host/nodescale-gateway"
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# The stub docker: `container inspect zigbee2mqtt` answers from state (missing, running, paused,
# restarting or stopped), after failing as a daemon that does not answer while down holds a count
# above 0; `exec ... stat` prints held, the device numbers the container holds, or fails as an
# image with no stat does while nostat is there, and as Docker does for a paused or restarting
# container; `start` and `restart` are logged, and fail while refuse holds a count above 0, which
# each refusal lowers.
mkdir -p "$TMP/bin"
cat > "$TMP/bin/docker" << 'EOF'
#!/usr/bin/env bash
S="$STUB_DIR"
echo "docker $*" >> "$S/calls.log"
# The docker CLI warns on stderr, and goes on, when its own config cannot be read.
[ -f "$S/warn" ] && echo "WARNING: Error loading config file: /root/.docker/config.json: unexpected EOF" >&2
case "$1 ${2:-}" in
    "container inspect")
        n="$(cat "$S/down" 2> /dev/null || echo 0)"
        if [ "$n" -gt 0 ]; then
            echo $((n - 1)) > "$S/down"
            echo "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?" >&2
            exit 1
        fi
        case "$(cat "$S/state")" in
            missing) echo "Error: No such container: zigbee2mqtt" >&2; exit 1 ;;
            running) echo '[{"State": {"Status": "running", "Running": true, "Paused": false, "Restarting": false}}]' ;;
            paused) echo '[{"State": {"Status": "paused", "Running": true, "Paused": true, "Restarting": false}}]' ;;
            restarting) echo '[{"State": {"Status": "restarting", "Running": true, "Paused": false, "Restarting": true}}]' ;;
            *) echo '[{"State": {"Status": "exited", "Running": false, "Paused": false, "Restarting": false}}]' ;;
        esac ;;
    "exec zigbee2mqtt")
        case "$(cat "$S/state")" in
            paused) echo "Error response from daemon: container zigbee2mqtt is paused, unpause the container before exec" >&2; exit 1 ;;
            restarting) echo "Error response from daemon: container zigbee2mqtt is restarting, wait until the container is running" >&2; exit 1 ;;
        esac
        if [ -f "$S/nostat" ]; then
            echo 'OCI runtime exec failed: exec failed: unable to start container process: exec: "stat": executable file not found in $PATH: unknown' >&2
            exit 126
        fi
        cat "$S/held" ;;
    "start zigbee2mqtt" | "restart zigbee2mqtt")
        n="$(cat "$S/refuse" 2> /dev/null || echo 0)"
        if [ "$n" -gt 0 ]; then echo $((n - 1)) > "$S/refuse"; echo "Error response from daemon: busy" >&2; exit 1; fi
        echo running > "$S/state"; echo zigbee2mqtt ;;
esac
EOF
chmod +x "$TMP/bin/docker"

# case_dir <name> <state>: a gateway folder whose .env names a coordinator at D/ttyACM0 (a plain
# file, whose device numbers stat prints as 0:0), and the stub's state.
case_dir() {
    D="$TMP/$1"
    mkdir -p "$D"
    printf 'COMPOSE_FILE=compose.yml:zigbee/compose.zigbee.yml\nZIGBEE_SERIAL_PORT=%s/ttyACM0\n' "$D" > "$D/.env"
    : > "$D/ttyACM0"
    echo "$2" > "$D/state"
    echo 0:0 > "$D/held"
    : > "$D/calls.log"
}
run() {
    out="$(env NODESCALE_DIR="$D" STUB_DIR="$D" ZIGBEE_RULE="$D/rule" ZIGBEE_START_WAIT_S=0 PATH="$TMP/bin:$PATH" "$@" bash "$GW" zigbee-coordinator 2>&1)"
    code=$?
}
calls() { grep -c "^docker $1" "$D/calls.log"; }

case_dir stopped stopped
run
check "stopped, with the coordinator there: starts zigbee2mqtt" \
    '[ "$code" = 0 ] && [ "$(calls "start zigbee2mqtt")" = 1 ] && grep -q "starting zigbee2mqtt" <<< "$out"'

case_dir same running
run
check "running on the coordinator as it is: left alone" \
    '[ "$code" = 0 ] && [ "$(calls "start")" = 0 ] && [ "$(calls "restart")" = 0 ] && grep -q "is running with the coordinator" <<< "$out"'

case_dir replug running
echo a6:1 > "$D/held"
run
check "running on another device than the coordinator now (a replug): restarts it" \
    '[ "$code" = 0 ] && [ "$(calls "restart zigbee2mqtt")" = 1 ] && grep -q "a replug" <<< "$out"'

case_dir replug-warn running
echo a6:1 > "$D/held"
touch "$D/warn"
run
check "a replug while the docker CLI warns on stderr: still restarts it" \
    '[ "$code" = 0 ] && [ "$(calls "restart zigbee2mqtt")" = 1 ] && grep -q "a replug" <<< "$out"'

case_dir no-device stopped
rm "$D/ttyACM0"
run
check "no coordinator at the port: nothing started" \
    '[ "$code" = 0 ] && [ "$(calls "start")" = 0 ] && grep -q "no coordinator at $D/ttyACM0" <<< "$out"'

case_dir no-container missing
run
check "no zigbee2mqtt container (not a Zigbee gateway): nothing to do" \
    '[ "$code" = 0 ] && [ "$(calls "start")" = 0 ] && grep -q "no zigbee2mqtt container" <<< "$out"'

case_dir default-port stopped
printf 'ZIGBEE_SERIAL_PORT=\n' > "$D/.env"
run
check "ZIGBEE_SERIAL_PORT empty: looks at /dev/ttyACM0" \
    '[ "$code" = 0 ] && { grep -q "at /dev/ttyACM0" <<< "$out"; }'

case_dir busy stopped
echo 2 > "$D/refuse"
run
check "a start Docker refuses at first is tried again until it takes" \
    '[ "$code" = 0 ] && [ "$(calls "start zigbee2mqtt")" = 3 ]'

case_dir docker-down stopped
echo 2 > "$D/down"
run
check "Docker not answering at first (at boot): asked again, then started" \
    '[ "$code" = 0 ] && [ "$(calls "container inspect")" = 3 ] && [ "$(calls "start zigbee2mqtt")" = 1 ] &&
     grep -q "Docker could not say how zigbee2mqtt is" <<< "$out"'

case_dir docker-gone stopped
echo 99 > "$D/down"
run ZIGBEE_START_TRIES=3
check "Docker never answering: exit 1 after the tries, nothing started" \
    '[ "$code" = 1 ] && [ "$(calls "container inspect")" = 3 ] && [ "$(calls "start")" = 0 ]'

case_dir zero-tries stopped
run ZIGBEE_START_TRIES=0
check "ZIGBEE_START_TRIES=0 is a usage error" '[ "$code" = 2 ] && [ "$(calls "start")" = 0 ]'

case_dir refused stopped
echo 99 > "$D/refuse"
run ZIGBEE_START_TRIES=4
check "a start Docker keeps refusing: exit 1 after the tries, saying where to look" \
    '[ "$code" = 1 ] && [ "$(calls "start zigbee2mqtt")" = 4 ] && grep -q "did not start zigbee2mqtt in 4 tries" <<< "$out"'

case_dir no-stat running
touch "$D/nostat"
run
check "running, in an image with no stat: left running, said so, no restart" \
    '[ "$code" = 0 ] && [ "$(calls "restart")" = 0 ] && grep -q "cannot read the device zigbee2mqtt holds (OCI runtime exec failed" <<< "$out" &&
     grep -q "left running; after a replug, docker restart zigbee2mqtt" <<< "$out"'

case_dir paused paused
echo a6:1 > "$D/held"
run
check "paused (by hand): left paused, said so, nothing started or restarted" \
    '[ "$code" = 0 ] && [ "$(calls "start")" = 0 ] && [ "$(calls "restart")" = 0 ] &&
     grep -q "zigbee2mqtt is paused: left paused; docker unpause zigbee2mqtt resumes it, and after a replug, docker restart zigbee2mqtt" <<< "$out" &&
     ! grep -q "left running" <<< "$out"'

case_dir restarting restarting
echo a6:1 > "$D/held"
run
check "restarting under its restart policy: left to Docker, said so, nothing started or restarted" \
    '[ "$code" = 0 ] && [ "$(calls "start")" = 0 ] && [ "$(calls "restart")" = 0 ] &&
     grep -q "zigbee2mqtt is restarting under its restart policy: left to Docker, which gives it the coordinator at $D/ttyACM0 as it starts" <<< "$out" &&
     ! grep -q "left running" <<< "$out"'

# The udev rule install.sh wrote, against ZIGBEE_SERIAL_PORT now: a port under /dev with no
# device there, so the run itself does nothing.
rule() { printf '# The Zigbee coordinator\nACTION=="add", SUBSYSTEM=="tty", %s, TAG+="systemd", ENV{SYSTEMD_WANTS}+="nodescale-zigbee-coordinator.service"\n' "$1" > "$D/rule"; }
case_dir rule-same stopped
sed -i.bak 's|^ZIGBEE_SERIAL_PORT=.*|ZIGBEE_SERIAL_PORT=/dev/nodescale-test-absent|' "$D/.env" && rm -f "$D/.env.bak"
rule 'KERNEL=="nodescale-test-absent"'
run
check "the rule names ZIGBEE_SERIAL_PORT's port: no warning" '[ "$code" = 0 ] && ! grep -q warning <<< "$out"'
rule 'SYMLINK=="serial/by-id/usb-Example_Coordinator_01-if00"'
run
check "the rule names another port (.env edited since install.sh): a warning saying what to run, the run as before" \
    '[ "$code" = 0 ] && grep -q "no coordinator at /dev/nodescale-test-absent" <<< "$out" &&
     grep -q "warning: $D/rule starts zigbee2mqtt when /dev/serial/by-id/usb-Example_Coordinator_01-if00 appears, but ZIGBEE_SERIAL_PORT is /dev/nodescale-test-absent: run install.sh --radio zigbee again" <<< "$out"'

: > "$D/rule"
run
check "a rule naming no port (edited by hand): a warning saying what to run" \
    '[ "$code" = 0 ] && grep -q "warning: $D/rule names no port, and ZIGBEE_SERIAL_PORT is /dev/nodescale-test-absent: run install.sh --radio zigbee again" <<< "$out"'

case_dir usage stopped
out="$(env NODESCALE_DIR="$D" STUB_DIR="$D" PATH="$TMP/bin:$PATH" bash "$GW" zigbee-coordinator extra 2>&1)"
code=$?
check "an argument is a usage error" '[ "$code" = 2 ] && [ "$(calls "start")" = 0 ]'

echo "test_zigbee_coordinator: $fails failed"
[ "$fails" -eq 0 ]
