#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
#
# Holds cmake/sisdk.cmake's sisdk_use_dir to the SDK root tools/sdk_fetch.sh
# accepts: a project's simplicity_sdk link to a folder holding
# simplicity_sdk.slcs configures, whatever folders the SDK has (the SDK slt
# installs has no platform/ at its root); a link to any other folder, or none,
# stops the configure. A configure-only project (no compiler) in a temporary
# folder, with the dev profile.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cmake=$(command -v cmake) || { echo "sisdk.test: skipped, it needs cmake"; exit 0; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fails=0
# The configure runs with the dev profile whatever the caller's environment
# says: it unsets the variable cmake/secure_profile.cmake reads the profile from.
# The name is read from that file, so the test follows it if it changes.
profile_var=$(sed -n 's/.*\$ENV{\([A-Z_]*SECURE_BUILD\)}.*/\1/p' "$here/../cmake/secure_profile.cmake" | head -1)
[ -n "$profile_var" ] || { echo "sisdk.test: FAIL: cmake/secure_profile.cmake reads no \$ENV{..._SECURE_BUILD}"; exit 1; }

mkdir -p "$tmp/proj/p_cmake" "$tmp/slt-sdk/platform_core" "$tmp/not-sdk/platform"
: > "$tmp/slt-sdk/simplicity_sdk.slcs"
cat > "$tmp/proj/p_cmake/CMakeLists.txt" <<EOF
cmake_minimum_required(VERSION 3.20)
project(p NONE)
set(COPIED_SDK_PATH simplicity_sdk_x)
include("$here/../cmake/sisdk.cmake")
add_library(p INTERFACE)
sisdk_use_dir(p)
message(STATUS "sisdk: SISDK_DIR=\${SISDK_DIR}")
EOF

configure() {   # <name> <link target or ""> <want rc> <want line>
    rm -rf "$tmp/proj/simplicity_sdk_x" "$tmp/build"
    [ -z "$2" ] || ln -s "$2" "$tmp/proj/simplicity_sdk_x"
    out=$(env -u "$profile_var" "$cmake" -S "$tmp/proj/p_cmake" -B "$tmp/build" 2>&1); rc=$?
    [ "$rc" -eq 0 ] || rc=1
    if [ "$rc" -eq "$3" ] && printf '%s\n' "$out" | grep -q "$4"; then echo "ok   $1"
    else echo "FAIL $1: exit $rc, want $3 and /$4/"; printf '%s\n' "$out" | tail -6 | sed 's/^/     /'; fails=$((fails + 1)); fi
}

configure "the SDK slt installs (simplicity_sdk.slcs, no platform/) configures" "$tmp/slt-sdk" 0 "SISDK_DIR=$tmp/proj/simplicity_sdk_x"
configure "a folder that is no SDK root stops the configure" "$tmp/not-sdk" 1 "is not an SDK"
configure "no link stops the configure" "" 1 "is not an SDK"

echo "sisdk.test: $fails failure(s)"
[ "$fails" -eq 0 ]
