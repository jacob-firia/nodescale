// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* nv_refused: how often nodescale.nv logs a refused write.
 *
 * An application that writes on at a full store is refused at every put(),
 * and each refusal was an ERROR line; at WARNING or worse a line also goes
 * to the tokenized log ring, which the gateway reads and which survives a
 * reset, so a flood pushes out the ring's history (tens of thousands of
 * lines in minutes). The first refusal is logged; after it, one line a
 * minute at most, carrying the count refused since the line before.
 *
 * Policy only, so the host tests check it (core/tests/test_nv_refused.c).
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#define NV_REFUSED_LOG_MS 60000u

typedef struct {
  uint64_t logged_ms;   // the last line's time
  uint32_t unlogged;    // refused since it, with no line
  bool any;             // a line logged since boot
} nv_refused_t;

/** A write refused at @p now_ms: true when it gets a line, with in
 *  @p unlogged the count refused since the line before, which had none. */
static inline bool nv_refused_log(nv_refused_t *r, uint64_t now_ms, uint32_t *unlogged)
{
  if (r->any && now_ms - r->logged_ms < NV_REFUSED_LOG_MS) {
    r->unlogged++;
    return false;
  }
  *unlogged = r->unlogged;
  r->unlogged = 0;
  r->any = true;
  r->logged_ms = now_ms;
  return true;
}
