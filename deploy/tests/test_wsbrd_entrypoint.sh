#!/bin/bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The wsbrd entrypoint's start-up decisions, with no radio and no wsbrd: a fake wsbrd on PATH
# records the arguments it was given and exits.
#
#   - No radio: with the configured serial device missing, the entrypoint says so and idles,
#     starts no wsbrd, and exits 0 on TERM (what `docker stop` sends).
#   - A device that exists skips that branch.
#   - Credentials: for each of key, certificate and authority the configuration does not name,
#     wsbrd is given the config folder's own file when it is there; when one is not, the
#     entrypoint names the missing ones and idles, starting no wsbrd. One the configuration
#     names is left alone.
#   - Which value counts: `-o name=value` wins over the -F file, the file's last line wins, and
#     text after # is a comment.
#
#     bash deploy/tests/test_wsbrd_entrypoint.sh

set -euo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
ENTRYPOINT="$( dirname "$SCRIPT_DIR" )/wsbrd/entrypoint.sh"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

FAILURES=0
fail() { echo "FAIL: $*"; FAILURES=$((FAILURES + 1)); }
pass() { echo "  ok: $*"; }

# fake <dir>: a fake wsbrd that writes one argument per line to <dir>/args, and a config.
fake() {
    local dir="$1"
    mkdir -p "$dir/bin" "$dir/config" "$dir/dev"
    cat > "$dir/bin/wsbrd" <<EOF
#!/bin/bash
printf '%s\n' "\$@" > "$dir/args"
EOF
    chmod +x "$dir/bin/wsbrd"
    cat > "$dir/config/wsbrd.conf" <<EOF
uart_device = $dir/dev/ttyACM0   # the RCP
uart_device = $dir/dev/ttyRCP
#uart_device = /nowhere
EOF
}
run() { # run <dir> [wsbrd argument ...]: to its end (the fake wsbrd exits at once)
    local dir="$1"
    shift
    env PATH="$dir/bin:$PATH" \
        "$SCRIPT_DIR/run_timeout.sh" 20 bash "$ENTRYPOINT" -F "$dir/config/wsbrd.conf" "$@" > "$dir/out" 2>&1 || true
}

own_creds() { : > "$1/config/br_key.pem"; : > "$1/config/br_cert.pem"; : > "$1/config/ca_cert.pem"; }
idle_run() { # idle_run <dir> [wsbrd argument ...]: until it idles, then TERM; $status is its exit
    local dir="$1" pid
    shift
    env PATH="$dir/bin:$PATH" bash "$ENTRYPOINT" -F "$dir/config/wsbrd.conf" "$@" > "$dir/out" 2>&1 & pid=$!
    for _ in $(seq 1 50); do grep -q "; idle" "$dir/out" 2> /dev/null && break; sleep 0.1; done
    kill -TERM "$pid" 2> /dev/null || true
    status=0
    wait "$pid" 2> /dev/null || status=$?
}

# --- no radio ---
fake "$TMP/nodev"
idle_run "$TMP/nodev"
if [ -e "$TMP/nodev/args" ]; then
    fail "no radio device: wsbrd started"
elif grep -q "no radio device at $TMP/nodev/dev/ttyRCP; idle" "$TMP/nodev/out" && [ "$status" = 0 ]; then
    pass "no radio device: idles at the file's last uart_device, no wsbrd, exits 0 on TERM"
else
    fail "no radio device ($status): $(cat "$TMP/nodev/out")"
fi

# --- a device that exists, given with -o ---
fake "$TMP/dev"
own_creds "$TMP/dev"
: > "$TMP/dev/dev/ttyAMA2"
run "$TMP/dev" -o "uart_device=$TMP/dev/dev/ttyAMA2"
if [ -e "$TMP/dev/args" ] && ! grep -q "; idle" "$TMP/dev/out"; then
    pass "-o uart_device wins over the file, and an existing device starts wsbrd"
else
    fail "existing device: $(cat "$TMP/dev/out")"
fi

# --- a radio, and no credentials of the network's own ---
fake "$TMP/nocreds"
: > "$TMP/nocreds/dev/ttyRCP"
idle_run "$TMP/nocreds"
if [ -e "$TMP/nocreds/args" ]; then
    fail "no credentials: wsbrd started with $(tr '\n' ' ' < "$TMP/nocreds/args")"
elif grep -q "no br_key.pem br_cert.pem ca_cert.pem in $TMP/nocreds/config: the network has no credentials of its own" "$TMP/nocreds/out" \
    && grep -q "; idle" "$TMP/nocreds/out" && [ "$status" = 0 ]; then
    pass "no credentials: names all three, idles with no wsbrd, exits 0 on TERM"
else
    fail "no credentials ($status): $(cat "$TMP/nocreds/out")"
fi

fake "$TMP/part"
: > "$TMP/part/dev/ttyRCP"
: > "$TMP/part/config/ca_cert.pem"
idle_run "$TMP/part"
if [ ! -e "$TMP/part/args" ] && grep -q "no br_key.pem br_cert.pem in $TMP/part/config" "$TMP/part/out"; then
    pass "some credentials: names the missing ones and idles"
else
    fail "some credentials: $(cat "$TMP/part/out")"
fi

# --- the network's own certificates ---
fake "$TMP/own"
: > "$TMP/own/dev/ttyRCP"
: > "$TMP/own/config/br_key.pem"
: > "$TMP/own/config/br_cert.pem"
: > "$TMP/own/config/ca_cert.pem"
run "$TMP/own"
if [ -e "$TMP/own/args" ] \
    && grep -qx "key=$TMP/own/config/br_key.pem" "$TMP/own/args" \
    && grep -qx "certificate=$TMP/own/config/br_cert.pem" "$TMP/own/args" \
    && grep -qx "authority=$TMP/own/config/ca_cert.pem" "$TMP/own/args"; then
    pass "certificates in the config folder: wsbrd is given them"
else
    fail "own certificates: $(tr '\n' ' ' < "$TMP/own/args" 2> /dev/null) / $(cat "$TMP/own/out")"
fi
if [ "$(sed -n '1,2p' "$TMP/own/args" | tr '\n' ' ')" = "-F $TMP/own/config/wsbrd.conf " ]; then
    pass "wsbrd gets the entrypoint's arguments first, unchanged"
else
    fail "argument order: $(tr '\n' ' ' < "$TMP/own/args")"
fi

# --- credentials the configuration names ---
fake "$TMP/named"
: > "$TMP/named/dev/ttyRCP"
printf 'key = /etc/site/key.pem\ncertificate = /etc/site/cert.pem\nauthority = /etc/site/ca.pem\n' >> "$TMP/named/config/wsbrd.conf"
run "$TMP/named"
if [ -e "$TMP/named/args" ] && ! grep -q '^key=\|^certificate=\|^authority=' "$TMP/named/args"; then
    pass "credentials the configuration names are left to wsbrd"
else
    fail "named credentials: $(tr '\n' ' ' < "$TMP/named/args" 2> /dev/null) / $(cat "$TMP/named/out")"
fi

echo ""
if [ "$FAILURES" -gt 0 ]; then
    echo "$FAILURES FAILURE(S)"
    exit 1
fi
echo "all wsbrd entrypoint checks passed"
