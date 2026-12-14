// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* tx_power: a node's transmit power settings as its radios take them.
 *
 * node.txPwrMain and node.txPwrCoproc are settings in dBm, kept in NV like
 * every RW_NV property and written by the gateway or by `dm node <prop>
 * <value>` at the console. A radio takes a setting held to
 * NODE_TX_POWER_LEAST..NODE_TX_POWER_MOST: the gateway refuses a write
 * outside them, and tx_power_dbm() holds whatever NV holds. The radio then
 * holds the request to what its part delivers.
 *
 * The main SoC's mesh radio reads its setting when the network starts. The
 * coprocessor forgets its power when it resets, so the core sends the
 * setting at the start of every link session and again whenever it
 * changes: tx_power_due() says when, tx_power_sent() records a send, and
 * tx_power_session() starts a session over.
 *
 * Policy only, with no link and no clock, so the host tests drive it
 * (core/tests/test_tx_power.c). coproc_core.c calls it on AppMain.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "features.h"

/** A setting as a radio takes it: held to the node's bounds. */
static inline int8_t tx_power_dbm(int32_t setting)
{
  if (setting < NODE_TX_POWER_LEAST) {
    return (int8_t)NODE_TX_POWER_LEAST;
  }
  if (setting > NODE_TX_POWER_MOST) {
    return (int8_t)NODE_TX_POWER_MOST;
  }
  return (int8_t)setting;
}

typedef struct {
  bool sent;     // this session's coprocessor has been sent a power
  int8_t dbm;    // the power it was sent
} tx_power_replay_t;

/** A link session started: the coprocessor holds no power of ours. */
static inline void tx_power_session(tx_power_replay_t *r)
{
  r->sent = false;
}

/** @return true when @p setting is to be sent now, as @p *dbm: nothing sent
 *  this session yet, or a power other than the one sent. */
static inline bool tx_power_due(const tx_power_replay_t *r, int32_t setting, int8_t *dbm)
{
  int8_t want = tx_power_dbm(setting);
  if (r->sent && r->dbm == want) {
    return false;
  }
  *dbm = want;
  return true;
}

/** @p dbm went out on the link. A refusal in its reply is logged, not
 *  retried: the next change or session sends again. */
static inline void tx_power_sent(tx_power_replay_t *r, int8_t dbm)
{
  r->sent = true;
  r->dbm = dbm;
}
