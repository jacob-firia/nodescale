#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
#
# Holds the headers that wrap a generated config header with #include_next to
# the values the images need. Each is read through the include path its
# projects give it (the wrapper's folder ahead of config/), over a header
# shaped like the one the port's generator writes:
# - ports/wp2/wp2_mg24_app/ot_rtos/: OpenThread's app and serial tasks on and a
#   4608-byte stack task come out with both tasks off and 6144 bytes;
# - ports/dk_fg25/dk_fg25_app/pti/: the radio board's packet trace pins come out
#   undefined.
# Each project must put the folder ahead of config/ and pin the SDK header
# the generator writes from.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
ports=$(cd "$here/../../ports" && pwd)
cc=${CC:-cc}
command -v "$cc" >/dev/null 2>&1 || { echo "sdk_wrappers.test: skipped, it needs a C compiler"; exit 0; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fails=0
ok() { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails + 1)); }

mkdir -p "$tmp/config"
cat > "$tmp/config/sl_openthread_rtos_config.h" <<'EOF'
#ifndef SL_OPENTHREAD_RTOS_CONFIG_H
#define SL_OPENTHREAD_RTOS_CONFIG_H
#ifndef SL_OPENTHREAD_STACK_TASK_MEM_SIZE
#define SL_OPENTHREAD_STACK_TASK_MEM_SIZE (4608)
#endif
#define SL_OPENTHREAD_ENABLE_APP_TASK  (1)
#define SL_OPENTHREAD_ENABLE_SERIAL_TASK (1)
#endif
EOF
printf '#include "sl_openthread_rtos_config.h"\n' > "$tmp/use.c"
defs=$("$cc" -E -dM -I"$ports/wp2/wp2_mg24_app/ot_rtos" -I"$tmp/config" "$tmp/use.c" 2>&1) || defs=
for want in "SL_OPENTHREAD_ENABLE_APP_TASK (0)" "SL_OPENTHREAD_ENABLE_SERIAL_TASK (0)" \
    "SL_OPENTHREAD_STACK_TASK_MEM_SIZE (6144)"; do
    # A here-string, not a pipe: with pipefail, grep -q quitting at its match
    # can leave printf a broken pipe, and the match would read as a miss.
    if grep -qx "#define $want" <<<"$defs"; then ok "$want"; else fail "$want"; fi
done

mkdir -p "$tmp/pti"
cat > "$tmp/pti/sl_rail_util_pti_config.h" <<'EOF2'
#define SL_RAIL_UTIL_PTI_MODE SL_RAIL_PTI_MODE_DISABLED
#define SL_RAIL_UTIL_PTI_DOUT_PORT SL_GPIO_PORT_D
#define SL_RAIL_UTIL_PTI_DOUT_PIN 3
#define SL_RAIL_UTIL_PTI_DFRAME_PORT SL_GPIO_PORT_D
#define SL_RAIL_UTIL_PTI_DFRAME_PIN 4
EOF2
printf '#include "sl_rail_util_pti_config.h"\n' > "$tmp/pti.c"
defs=$("$cc" -E -dM -I"$ports/dk_fg25/dk_fg25_app/pti" -I"$tmp/pti" "$tmp/pti.c" 2>&1) || defs=
if grep -q 'SL_RAIL_UTIL_PTI_D\(OUT\|FRAME\)_' <<<"$defs"; then fail "dk_fg25_app names no trace pins"
elif grep -qx '#define SL_RAIL_UTIL_PTI_MODE SL_RAIL_PTI_MODE_DISABLED' <<<"$defs"; then ok "dk_fg25_app names no trace pins"
else fail "dk_fg25_app names no trace pins (the generated header was not read)"; fi

wired() {   # <project cmake folder under ports/> <wrapper folder as the CMakeLists names it> <pinned SDK path>
    local f="$ports/$1/CMakeLists.txt"
    # The folder is on the BEFORE line or the line after it.
    if grep -A1 'target_include_directories(slc BEFORE PUBLIC' "$f" | grep -q "/$2\")"; then
        ok "$1 puts $2 ahead of config/"
    else fail "$1 puts $2 ahead of config/"; fi
    if grep -q "sdk_pin($3" "$f"; then ok "$1 pins $3"; else fail "$1 pins $3"; fi
}
wired wp2/wp2_mg24_app/wp2_mg24_app_cmake ot_rtos openthread/config/sl_openthread_rtos_config.h
wired dk_mg24/dk_mg24_app/dk_mg24_app_cmake wp2_mg24_app/ot_rtos openthread/config/sl_openthread_rtos_config.h
wired dk_fg25/dk_fg25_app/dk_fg25_app_cmake pti boards/hardware/board/config/brd4270b_brd4002a/sl_rail_util_pti_config.h

echo "sdk_wrappers.test: $fails failure(s)"
[ "$fails" -eq 0 ]
