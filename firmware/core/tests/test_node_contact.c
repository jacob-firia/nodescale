// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Host unit test for node_contact.h — when the registration latch stops being
// believable.
//
//   make -C firmware/core/tests               (or: cc -std=c11 -Wall -Wextra
//   -Werror test_node_contact.c && ./a.out)
//
// Each check is one field case or one boundary, named so a failure reads as a
// sentence. No stubs — the header has no dependencies.
#include <stdio.h>

#include "../node_contact.h"  // by path: no -I, so no device header can shadow a system one

static int g_failed = 0;
static int g_ran = 0;

#define CHECK(cond, name)                                        \
  do {                                                           \
    g_ran++;                                                     \
    if (!(cond)) {                                               \
      g_failed++;                                                \
      printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, (name));    \
    }                                                            \
  } while (0)

static void test_contact_stale(void)
{
  const uint32_t A = NODE_REGISTERED_STALE_MS;
  const uint32_t R = NODE_REGISTERED_REQUEST_STALE_MS;
  CHECK(A == 100000U, "ten 10 s advertisement periods is 100 s");
  CHECK(R == 600000U, "the request bound is ten minutes, several fleet sweeps");
  CHECK(R > A, "a poll keeps the latch alive longer than an advertisement does");
  CHECK(!node_contact_stale(0, 0), "fresh on both clocks is not stale");
  CHECK(!node_contact_stale(A, R), "exactly both bounds is still current");
  CHECK(node_contact_stale(A + 1, R + 1), "one ms past both bounds is stale");
  CHECK(!node_contact_stale(A + 1, 0), "a 100 s advertisement gap with a poll landing is NOT stale (dead adv socket, alive unicast)");
  CHECK(!node_contact_stale(A + 1, R), "bursty multicast loss alone never unregisters a polled node");
  CHECK(!node_contact_stale(0, R + 1), "advertisements arriving with no poll for 10 min is not stale (slow sweep, live multicast)");
  CHECK(node_contact_stale(72U * 3600U * 1000U, 72U * 3600U * 1000U), "three days on both is stale");
  CHECK(node_contact_stale(UINT32_MAX, UINT32_MAX), "saturated ages on both are stale");
}

int main(void)
{
  test_contact_stale();

  printf("%s: %d checks, %d failed\n", g_failed ? "FAIL" : "PASS", g_ran, g_failed);
  return g_failed ? 1 : 0;
}
