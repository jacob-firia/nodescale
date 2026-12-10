// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* port_core — the board on the 40-pin header, through the coprocessor's
 * port (TheoryOfOps.md 7.4, core/coproc_link/coproc_link.h, port).
 *
 * The board speaks core/uart_rpc as the coprocessor link does: each request
 * ["name", [id, args...]] gets one reply ["re", [id, status, results...]],
 * and events carry no id.
 * The coprocessor relays the frames without reading them;
 * this module matches replies to requests by id, times them out, keeps the
 * port open across coprocessor resets (each new link session reopens it) and hands
 * events to the application. The board's own requests are its business: the
 * core encodes and decodes none of them. Two clients use it: nodescale.port (the
 * VM, through the port_core_vm_*() calls) and the `port` command.
 *
 * port_core_init() and everything not marked otherwise run in AppMain.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "coproc_link_client.h"

#define PORT_CORE_DEFAULT_BAUD   921600
#define PORT_CORE_TIMEOUT_MS     1000    // a request's default timeout
#define PORT_CORE_TIMEOUT_MAX_MS 10000

/** A request's reply: on COPROC_LINK_OK the whole reply frame, ["re", [id,
 *  status, results...]], valid during the call. On an error (no reply in
 *  time, COPROC_LINK_E_TIMEOUT; the port closed or the link down) NULL. */
typedef void (*port_reply_cb_t)(int status, const uint8_t *reply, size_t len, void *ctx);

/** Handle port_rx, reopen the port each session, register `port`. AppMain,
 *  after coproc_link_client_init() and before cli_init(). */
void port_core_init(void);

/** Open the port at @p baud, or change its rate; @p cb (may be NULL) gets the
 *  coprocessor's answer. The port stays open across link sessions until closed. */
void port_core_open(uint32_t baud, coproc_link_reply_cb_t cb, void *ctx);
void port_core_close(void);
bool port_core_is_open(void);

/** Send request @p msg, ["name", [id, args...]], whose id no other request
 *  waiting has. @p cb gets the reply or the failure within @p timeout_ms
 *  (0: PORT_CORE_TIMEOUT_MS). Returns COPROC_LINK_OK, or a COPROC_LINK_E_* and calls
 *  nothing: E_ARGS (not a request, or its id is in use), E_STATE (the port is
 *  closed or the link down), E_NO_SPACE (too many waiting). */
int port_core_call(const uint8_t *msg, size_t len, uint32_t timeout_ms, port_reply_cb_t cb, void *ctx);

/* ------------------------------------------------- the VM's (nodescale.port) */

/** Open or close the port and wait for the coprocessor. Returns COPROC_LINK_OK or an
 *  COPROC_LINK_E_*. VM task. */
int port_core_vm_open(uint32_t baud);
int port_core_vm_close(void);

/** The id for the VM's next request. VM task. */
int64_t port_core_vm_next_id(void);

/** Send @p msg and wait for its reply, copied into @p reply (up to @p cap
 *  bytes, its length in *@p reply_len). Returns COPROC_LINK_OK or a COPROC_LINK_E_*
 *  (COPROC_LINK_E_TIMEOUT: no reply). VM task. */
int port_core_vm_call(const uint8_t *msg, size_t len, uint32_t timeout_ms, uint8_t *reply, size_t cap,
                      size_t *reply_len);

/* The VM's requests that do not wait (nodescale.port.call_async): the VM starts
 * one and goes on; AppMain sends it, and on its reply or failure wakes the VM
 * (vm_wake()), which then takes the result. A handle names one request; it
 * stays the VM's until port_core_vm_forget(). */

/** How many requests the VM may have started and not yet forgotten. */
#define PORT_CORE_VM_ASYNC_SLOTS 2

/** Start request @p msg, as port_core_vm_call() sends it, without waiting;
 *  its handle into *@p handle. Returns COPROC_LINK_OK, or COPROC_LINK_E_NO_SPACE
 *  (every slot is the VM's) or COPROC_LINK_E_ARGS (too long). VM task. */
int port_core_vm_start(const uint8_t *msg, size_t len, uint32_t timeout_ms, uint32_t *handle);

/** Whether request @p handle has its reply or its failure. Any task. */
bool port_core_vm_done(uint32_t handle);

/** A done request's outcome: COPROC_LINK_OK with the reply copied into @p reply
 *  (up to @p cap bytes, its length in *@p reply_len), or a COPROC_LINK_E_*.
 *  COPROC_LINK_E_STATE when it is not done or the handle is stale. VM task. */
int port_core_vm_result(uint32_t handle, uint8_t *reply, size_t cap, size_t *reply_len);

/** Give request @p handle's slot back, done or not: a reply that comes later
 *  is dropped. A stale handle is ignored. VM task. */
void port_core_vm_forget(uint32_t handle);

/** Keep the board's events for the VM (nodescale.port.on_event), or stop. Any task. */
void port_core_vm_listen(bool on);

/** Take the oldest event kept for the VM: its frame, ["name", [args...]],
 *  into @p out. False when none waits. Any task (the VM's event hook). */
bool port_core_take_event(uint8_t *out, size_t cap, size_t *len);

/** The VM restarts: stop listening, forget its requests that do not wait,
 *  and close the port if the VM opened it.
 *  VM task; does not wait. */
void port_core_release(void);
