// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* link_server — the MG24's end of the coprocessor link (core/coproc_link/coproc_link.h).
 *
 * Receives the FG25's requests and dispatches them to the ctl service here
 * and to the net (svc_net), ble (svc_ble) and port (svc_port) services; sends their replies
 * and events. Everything here runs in AppMain: the services hand work from
 * their stacks' tasks to AppMain before they reply or raise an event.
 */
#pragma once

#include <stdint.h>
#include "coproc_link.h"

// Open the link on FG_UART and say "boot". Call from app_start() after the
// services are initialized.
void link_server_init(void);

// Read what has arrived and dispatch it. The image calls it from its AppMain
// loop poll (app_set_loop_poll), every LINK_SERVER_POLL_MS at most.
void link_server_poll(void);
#define LINK_SERVER_POLL_MS  5

// A reply to request @p id: the envelope and status are written; add the
// results, then link_send(). AppMain only.
QCBOREncodeContext *link_reply_begin(int64_t id, int64_t status);
// A reply carrying only a status.
void link_reply(int64_t id, int64_t status);
// An event: add its arguments, then link_send(). AppMain only.
QCBOREncodeContext *link_event_begin(const char *name);
void link_send(void);
