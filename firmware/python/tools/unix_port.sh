#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# The MicroPython unix port with the node's numbers: single-precision floats
# (MICROPY_FLOAT_IMPL_FLOAT) and arbitrary-precision ints, as
# firmware/node/mp/mpconfigport.h builds them, so an application's
# pure modules run on the host with the node's float32 arithmetic.
#
#   firmware/python/tools/unix_port.sh [<dir>]           # prints the micropython binary's path
#   firmware/python/tools/unix_port.sh --twin [<dir>]    # the heap twin's VM instead
#   firmware/python/tools/unix_port.sh --trace [<dir>]   # the twin's tracing VM
#
# --trace builds the twin with each allocation put to its call chain, for an
# application's heap trace: the VM keeps the chain of bytecode frames
# (unix_twin/twin_trace.patch, which changes nothing unless
# MICROPY_TWIN_TRACE is set) and _twin counts each allocation against it. Its
# heap holds what the plain twin's does; only its speed differs.
#
# --twin builds the heap twin's VM, which an application's heap test runs
# it in: the same port 32-bit, with the node's heap-shaping configuration and
# the _twin module (tools/unix_twin/). It needs a 32-bit C library: gcc-multilib, or, where it
# cannot be installed, M32_SYSROOT naming the root of the unpacked
# libc6-i386, libc6-dev-i386 and lib32gcc-<n>-dev packages (apt-get download,
# dpkg -x), which links it statically.
#
# The repository vendors only part of MicroPython (no ports/), so this clones
# the same release (firmware/micropython/VERSION) into <dir> (default
# build/micropython-unix at the repository's root, git-ignored), applies
# this repository's patches to it (firmware/patches/micropython-<version>/, as the
# vendored copy carries them), and builds the unix port there with a "wp2"
# or "wp2-32" variant. A second run reuses the build.
set -euo pipefail

twin=0
trace=0
if [ "${1:-}" = "--twin" ]; then
    twin=1
    shift
elif [ "${1:-}" = "--trace" ]; then
    twin=1
    trace=1
    shift
fi
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../../.." && pwd)"
dir="${1:-$repo/build/micropython-unix}"
tag="$(awk '{print $1; exit}' "$repo/firmware/micropython/VERSION")"
variant_name=wp2
[ "$twin" = 1 ] && variant_name=wp2-32
[ "$trace" = 1 ] && variant_name=wp2-32-trace
bin="$dir/ports/unix/build-$variant_name/micropython"

if [ ! -x "$bin" ]; then
    if [ ! -d "$dir/.git" ]; then
        rm -rf "$dir"
        git clone -q --depth 1 --branch "$tag" https://github.com/micropython/micropython.git "$dir" >&2
    fi
    # The standard manifest freezes modules from micropython-lib.
    git -C "$dir" submodule update -q --init --depth 1 lib/micropython-lib >&2
    for p in "$repo/firmware/patches/micropython-$tag"/*.patch "$here/unix_twin/twin_trace.patch"; do
        [ -e "$p" ] || continue
        if git -C "$dir" apply --check "$p" 2>/dev/null; then
            git -C "$dir" apply "$p"
        elif ! git -C "$dir" apply --reverse --check "$p" 2>/dev/null; then
            echo "unix_port.sh: $(basename "$p") does not apply to $dir" >&2
            exit 1
        fi
    done
    variant="$dir/ports/unix/variants/$variant_name"
    mkdir -p "$variant"
    if [ "$twin" = 1 ]; then
        cp "$here/unix_twin/mpconfigvariant.h" "$here/unix_twin/mpconfigvariant.mk" \
           "$here/unix_twin/manifest.py" "$here/unix_twin/modtwin.c" "$variant/"
        if [ "$trace" = 1 ]; then
            echo 'CFLAGS += -DMICROPY_TWIN_TRACE=1' >> "$variant/mpconfigvariant.mk"
        fi
    else
        cat > "$variant/mpconfigvariant.h" <<'EOF'
// The node's numbers (firmware/node/mp/mpconfigport.h).
#define MICROPY_FLOAT_IMPL (MICROPY_FLOAT_IMPL_FLOAT)
#define MICROPY_LONGINT_IMPL (MICROPY_LONGINT_IMPL_MPZ)
#define MICROPY_CONFIG_ROM_LEVEL (MICROPY_CONFIG_ROM_LEVEL_EXTRA_FEATURES)
#include "../mpconfigvariant_common.h"
EOF
        cat > "$variant/mpconfigvariant.mk" <<'EOF'
FROZEN_MANIFEST ?= $(VARIANT_DIR)/../standard/manifest.py
EOF
    fi
    # No ffi, TLS or btree: the node has none, and they need libraries and
    # submodules a CI image does not carry. No threads for the twin: the
    # node has none, and a 32-bit libpthread is one more library to find.
    opts=(VARIANT=$variant_name MICROPY_PY_FFI=0 MICROPY_PY_SSL=0 MICROPY_PY_BTREE=0 MICROPY_USE_READLINE=0)
    if [ "$twin" = 1 ]; then
        opts+=(MICROPY_PY_THREAD=0)
        if [ -n "${M32_SYSROOT:-}" ]; then
            gcc_lib="$(ls -d "$M32_SYSROOT"/usr/lib/gcc/x86_64-linux-gnu/*/32 | head -1)"
            shim="$dir/ports/unix/build-$variant_name-shim.o"
            gcc -m32 -O2 -c "$here/unix_twin/m32_sysroot_shim.c" -o "$shim"
            opts+=("M32_CFLAGS=-isystem $M32_SYSROOT/usr/include/x86_64-linux-gnu -isystem /usr/include/x86_64-linux-gnu"
                   "M32_LDFLAGS=-static -B$M32_SYSROOT/usr/lib32 -B$gcc_lib -L$M32_SYSROOT/usr/lib32 -L$gcc_lib $shim")
        fi
    fi
    make -s -C "$dir/mpy-cross" -j"$(nproc)" >&2
    make -s -C "$dir/ports/unix" "${opts[@]}" -j"$(nproc)" >&2
fi
echo "$bin"
