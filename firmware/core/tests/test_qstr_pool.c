// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The VM's qstr pools grow as our patch to MicroPython bounds them
// (patches/micropython-v1.29.0/qstr-pool-growth-cap.patch): each new pool
// doubles the last, up to the port's MICROPY_ALLOC_QSTR_ENTRIES_MAX. Built
// against the reference port's mpconfigport.h and the vendored py/qstr.h, without
// the generated qstr tables (NO_QSTR).

#include <assert.h>
#include <stdio.h>

#include "py/qstr.h"

// The target's sizes (a 32-bit SoC), not the host's: qstr_pool_t's five words, then a pointer,
// a hash and a length a qstr, in GC blocks of 16 bytes.
#define TARGET_POOL_HEADER 24u
#define TARGET_ENTRY (4u + MICROPY_QSTR_BYTES_IN_HASH + MICROPY_QSTR_BYTES_IN_LEN)
#define FROZEN_POOL_ALLOC 10u   // mpy-tool's frozen pool: min(len, 10)

static size_t gc_bytes(size_t n) {
    return (n + 15u) / 16u * 16u;
}

// The heap the pools take once @p qstrs new qstrs are interned, and the largest
// pool.
static size_t pools(size_t qstrs, size_t *largest) {
    size_t alloc = FROZEN_POOL_ALLOC, room = 0, total = 0;
    *largest = 0;
    for (size_t i = 0; i < qstrs; i++) {
        if (room == 0) {
            alloc = qstr_pool_next_alloc(alloc);
            room = alloc;
            size_t b = gc_bytes(TARGET_POOL_HEADER + TARGET_ENTRY * alloc);
            total += b;
            if (b > *largest) {
                *largest = b;
            }
        }
        room--;
    }
    return total;
}

int main(void) {
    assert(MICROPY_ALLOC_QSTR_ENTRIES_MAX == 128);
    assert(MICROPY_QSTR_BYTES_IN_HASH == 2 && MICROPY_QSTR_BYTES_IN_LEN == 1);

    // Doubling, then the cap, and the cap holds.
    static const size_t steps[] = {20, 40, 80, 128, 128, 128};
    size_t alloc = FROZEN_POOL_ALLOC;
    for (size_t i = 0; i < sizeof steps / sizeof steps[0]; i++) {
        alloc = qstr_pool_next_alloc(alloc);
        assert(alloc == steps[i]);
    }
    assert(qstr_pool_next_alloc(64) == 128);
    assert(qstr_pool_next_alloc(100) == 128);
    assert(qstr_pool_next_alloc(5) == 10);

    // A large application's 1,626 new qstrs at start take 12,208 B, against
    // 18,000 B doubling, and no pool takes over 928 B of heap.
    size_t largest;
    assert(pools(1626, &largest) == 12208);
    assert(largest == 928);
    // A small application, under 150 qstrs, is as it was.
    assert(pools(140, &largest) == 1072);

    printf("qstr_pool: pools double to %u entries; 1626 qstrs take %u B\n",
           (unsigned)MICROPY_ALLOC_QSTR_ENTRIES_MAX, (unsigned)pools(1626, &largest));
    return 0;
}
