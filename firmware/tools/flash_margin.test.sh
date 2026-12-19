#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
#
# Holds build.sh's flash margin check to its rules, with a stand-in objdump and
# map: it prints the bytes left in the FLASH region and the margin it holds;
# under the margin it fails; with a margin, an image it cannot measure fails;
# with none, it passes quietly. With --require-margin, a margin of 0
# (FLASH_MARGIN_MIN=0, or a project with none) fails, and so does a build whose
# check never held a margin.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fails=0
check() { if (eval "$2") > "$tmp/last" 2>&1; then echo "ok   $1"; else echo "FAIL $1"; sed 's/^/     /' "$tmp/last"; fails=$((fails + 1)); fi; }

# A FLASH region of 0x10000 at 0x08000000. The image loads 0xe000 there (.text,
# and .data's copy stored in flash): 0x2000 (8192) left.
mkdir -p "$tmp/gcc/bin"
cat > "$tmp/app.map" <<'EOF'
Memory Configuration

Name             Origin             Length             Attributes
FLASH            0x08000000         0x00010000         xr
RAM              0x20000000         0x00008000         xrw
*default*        0x00000000         0xffffffff
EOF
cat > "$tmp/gcc/bin/arm-none-eabi-objdump" <<'EOF'
#!/bin/sh
cat <<'SECTIONS'

app.out:     file format elf32-littlearm

Sections:
Idx Name          Size      VMA       LMA       File off  Algn
  0 .text         0000d000  08000000  08000000  00010000  2**3
                  CONTENTS, ALLOC, LOAD, READONLY, CODE
  1 .data         00001000  20000000  0800d000  0001d000  2**2
                  CONTENTS, ALLOC, LOAD, DATA
  2 .bss          00004000  20001000  0800e000  0001e000  2**2
                  ALLOC
SECTIONS
EOF
chmod +x "$tmp/gcc/bin/arm-none-eabi-objdump"
: > "$tmp/app.out"

# build.sh, sourced: its functions, with main not run. In <commands>,
# `measure <project> [map]` checks the stand-in image against the map.
run() { # run -|--require-margin <commands>
  local require=false
  [[ "$1" == "--require-margin" ]] && require=true
  (
    # shellcheck source=../build.sh
    source "$here/../build.sh"
    set +e
    ARM_GCC_DIR="$tmp/gcc"
    require_margin=$require
    measure() { check_flash_margin "$1" "$tmp/app.out" "${2:-$tmp/app.map}"; }
    eval "$2"
  )
}

# passes <text> <run's arguments>: it succeeds, printing <text>.
# fails <text> <run's arguments>: it fails, saying <text>.
passes() { local out; out=$(run "$2" "$3" 2>&1) || return 1; grep -q -- "$1" <<<"$out"; }
fails() { local out; out=$(run "$2" "$3" 2>&1) && return 1; grep -q -- "$1" <<<"$out"; }

check "with a margin, the bytes left and the margin are printed" \
  'passes "flash *57344 of 65536, 8192 left (margin 2048)$" - "measure wp2_fg25_app"'
check "under the margin, the build fails" \
  'FLASH_MARGIN_MIN=8193 fails "under 8193 bytes of flash left" - "measure wp2_fg25_app"'
check "at the margin, it passes" \
  'FLASH_MARGIN_MIN=8192 passes "8192 left (margin 8192)$" - "measure wp2_fg25_app"'
check "with a margin, an image with no map fails" \
  'fails "flash margin not measured: no .*none.map" - "measure wp2_fg25_app \$tmp/none.map"'
check "with a margin, no objdump fails" \
  'fails "flash margin not measured: no objdump" - "ARM_GCC_DIR=\$tmp/none; measure wp2_fg25_app"'
check "with no margin (a dev kit's image), an image with no map passes" \
  'run - "measure dk_fg25_app \$tmp/none.map"'
check "FLASH_MARGIN_MIN=0 measures and passes" \
  'FLASH_MARGIN_MIN=0 passes "8192 left$" - "measure wp2_fg25_app"'

check "--require-margin: a margin held passes" \
  'passes "8192 left (margin 2048)$" --require-margin "measure wp2_fg25_app && margin_required_held wp2_fg25_app"'
check "--require-margin: FLASH_MARGIN_MIN=0 fails" \
  'FLASH_MARGIN_MIN=0 fails "no flash margin to hold" --require-margin "measure wp2_fg25_app"'
check "--require-margin: a project with no margin fails" \
  'fails "no flash margin to hold" --require-margin "measure dk_fg25_app"'
check "--require-margin: a build that never ran the check fails" \
  'fails "never measured and held" --require-margin "margin_required_held wp2_fg25_app"'
check "without it, a build that never ran the check passes" \
  'run - "margin_required_held wp2_fg25_app"'

if (( fails > 0 )); then
  echo "flash_margin.test.sh: $fails failed"
  exit 1
fi
echo "flash_margin.test.sh: ok"
