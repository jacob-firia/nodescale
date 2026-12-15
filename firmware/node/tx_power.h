// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* tx_power: a node's transmit power settings as its radios take them.
 *
 * node.txPwrMain and node.txPwrCoproc are settings in dBm, kept in NV like
 * every RW_NV property and written by the gateway or by `dm node <prop>
 * <value>` at the console. A radio takes a setting held to
 * NODE_TX_POWER_LEAST up to its own ceiling, which is its default
 * (NODE_TX_POWER_MAIN_MOST, NODE_TX_POWER_COPROC_MOST): the setting turns a
 * radio down, never above the power the device is certified at. The gateway
 * refuses a write outside them, and tx_power_dbm() holds whatever NV holds.
 * The radio then holds the request to what its part delivers.
 *
 * The main SoC's mesh radio reads its setting when the network starts. The
 * coprocessor forgets its power when it resets, so the core sends the
 * setting at the start of every link session and again whenever it
 * changes: tx_power_due() says when, tx_power_sent() records a send, and
 * tx_power_session() starts a session over.
 *
 * A power turned down too far can take a node off the mesh, so a node finds
 * its way back with no one at its console: the transmit power fallback. A
 * node out of gateway contact on both clocks (node_contact.h) for
 * TX_POWER_FALLBACK_AFTER_S, with a radio below its default, runs that
 * radio at its default until the node next restarts. On Wi-SUN the mesh link
 * must be down too; Thread decides on gateway contact alone. The
 * coprocessor's radio falls back at once. The main SoC's takes a power only
 * when its network starts, so the node restarts with the reset
 * reason TX_POWER_FALLBACK_REASON, after a per-node offset so a site does not
 * restart together. A boot after that reset, or after the rejoin
 * escalation's (TX_POWER_ESCALATION_REASON), runs each radio stored below
 * its default at the default. A radio at its default, which is also its
 * ceiling, never falls back. NV is
 * never written: the settings stay as stored, the `wisun`
 * and `coproc` commands say a fallback is in force, and the next ordinary
 * restart (node.rebootTmo, an update) runs the stored settings again. On
 * Thread a setting of another value ends the fallback at once
 * (tx_power_fallback_holds()).
 *
 * Policy only, with no link and no clock, so the host tests drive it
 * (core/tests/test_tx_power.c). coproc_core.c and the Wi-SUN mesh
 * (net_wisun_mesh.c) call it on AppMain.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "features.h"

/** Out of gateway contact this long, a radio below its default falls back.
 *  Longer than a Wi-SUN join takes on a medium network, and shorter than the
 *  rejoin escalation's 3 hours. */
#define TX_POWER_FALLBACK_AFTER_S (30U * 60U)

/** The reset reason of the fallback's restart, and the start of the rejoin
 *  escalation's: either one makes the next boot a fallback boot. */
#define TX_POWER_FALLBACK_REASON   "transmit power fallback"
#define TX_POWER_ESCALATION_REASON "rejoin escalation"

/** Whether this boot is a fallback boot: @p cause is the reset cause as
 *  reset_cause_str() names it, a software reset's reason in parentheses
 *  ("SYSREQ (rejoin escalation: ...)"). */
static inline bool tx_power_fallback_boot(const char *cause)
{
  return strstr(cause, "(" TX_POWER_FALLBACK_REASON) != NULL ||
         strstr(cause, "(" TX_POWER_ESCALATION_REASON) != NULL;
}

/** Whether a radio whose setting takes it to @p stored runs at @p deflt
 *  this boot: a fallback boot (@p cause), and a setting below the default. */
static inline bool tx_power_boot_falls_back(const char *cause, int8_t stored, int8_t deflt)
{
  return stored < deflt && tx_power_fallback_boot(cause);
}

/** Whether a fallback taken while the setting held @p at_fallback still
 *  holds now that it holds @p stored: a different setting ends it, since
 *  someone chose a power for the radio. Writing the same value again changes
 *  nothing the node can see, so it does not. A node still out of contact
 *  falls back again by the usual rule. */
static inline bool tx_power_fallback_holds(int8_t at_fallback, int8_t stored)
{
  return stored == at_fallback;
}

/** Whether a radio running at @p in_use falls back to @p deflt now: no
 *  gateway contact for @p after_s (@p contact_age_s, the younger of the two
 *  clocks) while @p link_up is false. On Wi-SUN, a link that is up means the
 *  power reaches the border router's mesh, so a silent gateway is not the
 *  power's doing. Thread passes false: a Thread link is also up for nodes
 *  that hear only each other in a partition of their own, so it says nothing
 *  about the gateway, and its fallback costs no restart. Only a
 *  power below the default falls back: one above it, were a radio's ceiling
 *  higher, would already reach at least as far. */
static inline bool tx_power_fallback_due(int8_t in_use, int8_t deflt, bool link_up,
                                         uint32_t contact_age_s, uint32_t after_s)
{
  return in_use < deflt && !link_up && contact_age_s >= after_s;
}

/** A setting as a radio takes it: held to NODE_TX_POWER_LEAST and the
 *  radio's ceiling @p most. */
static inline int8_t tx_power_dbm(int32_t setting, int8_t most)
{
  if (setting < NODE_TX_POWER_LEAST) {
    return (int8_t)NODE_TX_POWER_LEAST;
  }
  if (setting > most) {
    return most;
  }
  return (int8_t)setting;
}

/** The coprocessor's answer to the power last sent. */
typedef enum {
  TX_POWER_NO_REPLY = 0,
  TX_POWER_APPLIED,
  TX_POWER_REFUSED,
} tx_power_answer_t;

typedef struct {
  bool sent;                  // this session's coprocessor has been sent a power
  int8_t dbm;                 // the power it was sent
  tx_power_answer_t answer;   // its reply to that power
  bool radio_known;           // the reply said what the radio runs
  int8_t radio_dbm;           // what the radio runs, its part's limit applied
} tx_power_replay_t;

/** A link session started: the coprocessor holds no power of ours. */
static inline void tx_power_session(tx_power_replay_t *r)
{
  r->sent = false;
  r->answer = TX_POWER_NO_REPLY;
  r->radio_known = false;
}

/** @return true when @p setting (txPwrCoproc's) is to be sent now, as
 *  @p *dbm held to the coprocessor's bounds: nothing sent this session yet,
 *  or a power other than the one sent. */
static inline bool tx_power_due(const tx_power_replay_t *r, int32_t setting, int8_t *dbm)
{
  int8_t want = tx_power_dbm(setting, (int8_t)NODE_TX_POWER_COPROC_MOST);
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
  r->answer = TX_POWER_NO_REPLY;
  r->radio_known = false;
}

/** A send of @p dbm got no answer (the link timed out, or closed before the
 *  reply): the power may never have reached the radio, so the next
 *  tx_power_due() sends it again. Dropped when a later power was sent. */
static inline void tx_power_lost(tx_power_replay_t *r, int8_t dbm)
{
  if (r->sent && r->dbm == dbm) {
    r->sent = false;
    r->answer = TX_POWER_NO_REPLY;
    r->radio_known = false;
  }
}

/** The coprocessor answered a send of @p dbm. A late answer to a power sent
 *  before the last one says nothing about the power in use, and is dropped. */
static inline void tx_power_answered(tx_power_replay_t *r, int8_t dbm, bool applied)
{
  if (r->sent && r->dbm == dbm) {
    r->answer = applied ? TX_POWER_APPLIED : TX_POWER_REFUSED;
  }
}

/** The coprocessor's reply to a send of @p dbm also said what its radio runs,
 *  @p radio_dbm: less than was sent on a part that delivers less. Dropped,
 *  like the answer, when it is late. */
static inline void tx_power_radio(tx_power_replay_t *r, int8_t dbm, int8_t radio_dbm)
{
  if (r->sent && r->dbm == dbm && r->answer == TX_POWER_APPLIED) {
    r->radio_known = true;
    r->radio_dbm = radio_dbm;
  }
}
