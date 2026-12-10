// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The heap guard's floors (firmware/node/heap_guard.h): what a collection
// must leave for the supervisor not to start its clock.

#include <assert.h>
#include <stdio.h>

#include "heap_guard.h"

static int s_checks;
#define CHECK(c) do { assert(c); s_checks++; } while (0)

// A large application's largest request while it runs (its own heap test
// can hold it to a quarter of the block floor).
#define LARGEST_REQUEST 252u

static void the_floors_are_the_decided_ones(void)
{
  CHECK(HEAP_LOW_FREE == 8u * 1024u);
  CHECK(HEAP_LOW_BLOCK == 1024u);
  CHECK(HEAP_LOW_S == 60u);
  CHECK(HEAP_LOW_BLOCK >= 4u * LARGEST_REQUEST);
}

static void a_fragmented_heap_with_a_1_kb_block_is_not_low(void)
{
  // A large application on the reference node: about 18 KB free, the largest block 576
  // to 1,520 B after each collection. The 1 KB floor lets the larger ones
  // reset the clock; a 2 KB floor would hold every one low.
  CHECK(!heap_guard_low(18u * 1024u, 1520u));
  CHECK(!heap_guard_low(18u * 1024u, 1024u));
  CHECK(heap_guard_low(18u * 1024u, 1023u));
  CHECK(heap_guard_low(18u * 1024u, 576u));
}

static void little_free_is_low_whatever_the_block(void)
{
  CHECK(heap_guard_low(8u * 1024u - 1u, 8u * 1024u - 1u));
  CHECK(!heap_guard_low(8u * 1024u, 4096u));
}

int main(void)
{
  the_floors_are_the_decided_ones();
  a_fragmented_heap_with_a_1_kb_block_is_not_low();
  little_free_is_low_whatever_the_block();
  printf("test_heap_guard: %d checks ok\n", s_checks);
  return 0;
}
