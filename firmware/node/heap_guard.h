// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* heap_guard: when a collection leaves the application's GC heap low
 * (TheoryOfOps.md 5.8 item 4): the supervisor's backstop for a leak or
 * a fragmented heap, which restarts the application once every collection
 * for HEAP_LOW_S has been low.
 *
 * The floors. Under HEAP_LOW_FREE free is a leak's sign. Under HEAP_LOW_BLOCK
 * in one piece is fragmentation that may soon refuse an allocation: the floor
 * is four times the largest request a running application makes (a large
 * application's is about 252 B, which its own heap test can hold to a
 * quarter of this floor). MicroPython's collector does not compact, so a
 * floor far above the real requests restarts a healthy application: at 2 KB
 * a large application on the node is restarted about every 70 s with 18 KB
 * free.
 *
 * Policy only, so the host tests check it (core/tests/test_heap_guard.c).
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#define HEAP_LOW_FREE  (8u * 1024u)
#define HEAP_LOW_BLOCK (1u * 1024u)
#define HEAP_LOW_S     60u

/** A collection that left @p free bytes free, its largest free block
 *  @p block bytes, leaves the heap low. */
static inline bool heap_guard_low(uint32_t free, uint32_t block)
{
  return free < HEAP_LOW_FREE || block < HEAP_LOW_BLOCK;
}
