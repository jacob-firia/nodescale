#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
#
# Holds tools/slc_generate.sh's stamp to its rules under the shell options
# build.sh runs it with (set -euo pipefail): a project with no config/ folder
# (a bootloader's) gets a stamp, and the stamp changes when a .slcp, the
# slc_inputs.toml or an input in config/ (a .btconf) changes, but not for
# another file there (one slc or slc_inputs.py writes). Then holds its slc call
# to a generator limit of 300 s, which SLC_GENERATOR_TIMEOUT changes.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fails=0
check() { if (eval "$2") >/dev/null 2>&1; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }

SDK_FETCH_DIR=$(cd "$here/.." && pwd) SLC_CLI=slc
# shellcheck source=slc_generate.sh
source "$here/slc_generate.sh"

mkdir -p "$tmp/boot" "$tmp/app/config"
echo "project: boot" > "$tmp/boot/boot.slcp"
echo "project: app" > "$tmp/app/app.slcp"
echo "gatt" > "$tmp/app/config/a.btconf"
echo "radio" > "$tmp/app/config/a.radioconf"
echo "made by slc" > "$tmp/app/config/sl_x_cfg.h"

check "a project with no config/ folder gets a stamp" '_slc_stamp "$tmp/boot" /sdk'
check "a project with a config/ folder gets a stamp" '_slc_stamp "$tmp/app" /sdk'
a=$(_slc_stamp "$tmp/app" /sdk) || a=
echo "made again" > "$tmp/app/config/sl_x_cfg.h"
check "a generated header does not change the stamp" '[ "$(_slc_stamp "$tmp/app" /sdk)" = "$a" ]'
echo "radio 2" > "$tmp/app/config/a.radioconf"
check "a configurator file slc_inputs.py writes does not change the stamp" '[ "$(_slc_stamp "$tmp/app" /sdk)" = "$a" ]'
echo "gatt 2" > "$tmp/app/config/a.btconf"
check "an input in config/ changes the stamp" '[ "$(_slc_stamp "$tmp/app" /sdk)" != "$a" ]'
a=$(_slc_stamp "$tmp/app" /sdk) || a=
echo "[[file]]" > "$tmp/app/slc_inputs.toml"
check "slc_inputs.toml changes the stamp" '[ "$(_slc_stamp "$tmp/app" /sdk)" != "$a" ]'
b=$(_slc_stamp "$tmp/boot" /sdk) || b=
echo "project: boot 2" > "$tmp/boot/boot.slcp"
check "the .slcp changes the stamp" '[ "$(_slc_stamp "$tmp/boot" /sdk)" != "$b" ]'

# slc's generator limit: a stub slc records its arguments and folder.
printf '#!/bin/bash\n{ pwd; printf "%%s\\n" "$@"; } > "%s/args"\n' "$tmp" > "$tmp/slc"
chmod +x "$tmp/slc"
args() { tr '\n' ' ' < "$tmp/args"; }
SLC_CLI="$tmp/slc" _slc_run "$tmp/app" app /sdk
check "slc generates the project in its folder, from the SDK given" \
    '[ "$(head -1 "$tmp/args")" = "$(cd "$tmp/app" && pwd)" ] && args | grep -qF -- "generate -p app.slcp -s /sdk -o cmake -cpsdk"'
check "each generation cycle may take 300 s, not slc's 30 s" 'args | grep -qF -- "--generator-timeout 300"'
SLC_GENERATOR_TIMEOUT=900 SLC_CLI="$tmp/slc" _slc_run "$tmp/app" app /sdk
check "SLC_GENERATOR_TIMEOUT sets the limit" 'args | grep -qF -- "--generator-timeout 900"'

echo "slc_generate.test: $fails failure(s)"
[ "$fails" -eq 0 ]
