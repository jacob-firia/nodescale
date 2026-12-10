// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* coproc_link_client — the main SoC's end of the link (coproc_link_client.h). */

#include "coproc_link_client.h"

#include <string.h>
#include "core_port.h"
#include "uart_rpc/uart_rpc.h"
#include "log_ring.h"

// A session's replay (the network, every endpoint, BLE) is several at once.
#define MAX_PENDING   16
#define MAX_EVENTS    6
#define MAX_SESSION   4
#define TICK_MS       100
#define HELLO_RETRY_MS 1000

typedef struct {
  bool in_use;
  int64_t id;
  coproc_link_reply_cb_t cb;
  void *ctx;
  uint64_t deadline_ms;
} pending_t;

typedef struct {
  const char *name;
  coproc_link_event_cb_t cb;
} event_t;

static coproc_link_t s_link;
static pending_t s_pending[MAX_PENDING];
static pending_t *s_building;      // the request being encoded, until sent
static int64_t s_next_id = 1;
static event_t s_events[MAX_EVENTS];
static coproc_link_session_cb_t s_session_cbs[MAX_SESSION];

static bool s_up;
static bool s_suspended;           // the coprocessor's bootloader has the UART (coproc_link_client_suspend)
static bool s_hello_pending;
static bool s_ping_pending;
static uint64_t s_next_hello_ms;
static uint64_t s_next_ping_ms;
static unsigned s_pings_missed;
static coproc_link_peer_t s_peer;
static coproc_link_stats_t s_stats;

// ------------------------------------------------------------------ session

static void session_down(const char *why)
{
  s_hello_pending = false;
  s_ping_pending = false;
  s_next_hello_ms = 0;   // say hello at the next tick
  if (!s_up) {
    return;
  }
  s_up = false;
  core_log(CORE_LOG_WARNING, "Coprocessor link: session lost (%s)\n", why);
  for (int i = 0; i < MAX_SESSION && s_session_cbs[i] != NULL; i++) {
    s_session_cbs[i](false);
  }
}

static void hello_reply(int64_t status, QCBORDecodeContext *r, void *ctx)
{
  (void)ctx;
  s_hello_pending = false;
  if (status != COPROC_LINK_OK) {
    s_next_hello_ms = core_uptime_ms() + HELLO_RETRY_MS;
    return;
  }
  coproc_link_peer_t peer;
  memset(&peer, 0, sizeof peer);
  peer.version = coproc_link_get_float(r);
  UsefulBufC eui = coproc_link_get_bytes(r);
  peer.uptime_s = (uint32_t)coproc_link_get_int(r);
  peer.reset_cause = (uint32_t)coproc_link_get_int(r);
  if (QCBORDecode_GetError(r) != QCBOR_SUCCESS || eui.len != sizeof peer.eui64) {
    core_log(CORE_LOG_ERROR, "Coprocessor link: malformed hello reply\n");
    s_next_hello_ms = core_uptime_ms() + HELLO_RETRY_MS;
    return;
  }
  memcpy(peer.eui64, eui.ptr, sizeof peer.eui64);
  s_peer = peer;
  s_up = true;
  s_pings_missed = 0;
  s_next_ping_ms = core_uptime_ms() + COPROC_LINK_CLIENT_PING_MS;
  s_stats.sessions++;
  core_log(CORE_LOG_INFO, "Coprocessor link: coprocessor %.1f up %lu s, EUI-64 %02X%02X%02X%02X%02X%02X%02X%02X\n", (double)peer.version,
           (unsigned long)peer.uptime_s, peer.eui64[0], peer.eui64[1], peer.eui64[2], peer.eui64[3],
           peer.eui64[4], peer.eui64[5], peer.eui64[6], peer.eui64[7]);
  for (int i = 0; i < MAX_SESSION && s_session_cbs[i] != NULL; i++) {
    s_session_cbs[i](true);
  }
}

static void ping_reply(int64_t status, QCBORDecodeContext *r, void *ctx)
{
  (void)ctx;
  s_ping_pending = false;
  if (status != COPROC_LINK_OK) {
    if (++s_pings_missed >= COPROC_LINK_CLIENT_PINGS_LOST) {
      session_down("no ping replies");
    }
    return;
  }
  s_pings_missed = 0;
  uint32_t uptime_s = (uint32_t)coproc_link_get_int(r);
  uint32_t heap_size = (uint32_t)coproc_link_get_int(r);
  uint32_t heap_used = (uint32_t)coproc_link_get_int(r);
  uint32_t heap_peak = (uint32_t)coproc_link_get_int(r);
  uint8_t antenna = (uint8_t)coproc_link_get_int(r);
  uint32_t loop_max_us = (uint32_t)coproc_link_get_int(r);
  uint32_t poll_max_us = (uint32_t)coproc_link_get_int(r);
  if (QCBORDecode_GetError(r) == QCBOR_SUCCESS) {
    if (uptime_s + 1U < s_peer.uptime_s) {
      s_stats.coproc_boots++;
      session_down("the coprocessor restarted");
      return;
    }
    s_peer.uptime_s = uptime_s;
    s_peer.heap_size = heap_size;
    s_peer.heap_used = heap_used;
    s_peer.heap_peak = heap_peak;
    s_peer.antenna = antenna;
    if (loop_max_us > s_peer.loop_max_us) {
      s_peer.loop_max_us = loop_max_us;
    }
    if (poll_max_us > s_peer.poll_max_us) {
      s_peer.poll_max_us = poll_max_us;
    }
  }
}

// Timeouts, hello and ping: from the poll, at most every TICK_MS.
static uint64_t s_last_tick_ms;

static void tick(void)
{
  uint64_t now = core_uptime_ms();
  for (int i = 0; i < MAX_PENDING; i++) {
    pending_t *p = &s_pending[i];
    if (p->in_use && p != s_building && now >= p->deadline_ms) {
      p->in_use = false;
      s_stats.timeouts++;
      if (p->cb != NULL) {
        p->cb(COPROC_LINK_E_TIMEOUT, NULL, p->ctx);
      }
    }
  }
  if (!s_up && !s_hello_pending && now >= s_next_hello_ms) {
    if (coproc_link_client_request(COPROC_LINK_HELLO, hello_reply, NULL, 0) != NULL) {
      s_hello_pending = true;
      (void)coproc_link_client_send();
    }
  }
  if (s_up && !s_ping_pending && now >= s_next_ping_ms) {
    s_next_ping_ms = now + COPROC_LINK_CLIENT_PING_MS;
    if (coproc_link_client_request(COPROC_LINK_PING, ping_reply, NULL, 0) != NULL) {
      s_ping_pending = true;
      (void)coproc_link_client_send();
    }
  }
}

// ---------------------------------------------------------------- receiving

static void on_reply(QCBORDecodeContext *args)
{
  coproc_link_args_enter(args);
  int64_t id = coproc_link_get_int(args);
  int64_t status = coproc_link_get_int(args);
  if (QCBORDecode_GetError(args) != QCBOR_SUCCESS) {
    (void)coproc_link_args_exit(args);
    return;
  }
  for (int i = 0; i < MAX_PENDING; i++) {
    pending_t *p = &s_pending[i];
    if (p->in_use && p->id == id) {
      p->in_use = false;
      if (p->cb != NULL) {
        p->cb(status, status == COPROC_LINK_OK ? args : NULL, p->ctx);
      }
      break;
    }
  }
  // A reply after its timeout finds no request: dropped.
  (void)coproc_link_args_exit(args);
}

static void rx(const char *command, QCBORDecodeContext *args)
{
  if (strcmp(command, COPROC_LINK_REPLY) == 0) {
    on_reply(args);
    return;
  }
  s_stats.rx_events++;
  if (strcmp(command, COPROC_LINK_BOOT) == 0) {
    coproc_link_args_enter(args);
    (void)coproc_link_args_exit(args);
    s_stats.coproc_boots++;
    core_log(CORE_LOG_INFO, "Coprocessor link: the coprocessor started\n");
    session_down("the coprocessor restarted");
    return;
  }
  for (int i = 0; i < MAX_EVENTS && s_events[i].name != NULL; i++) {
    if (strcmp(s_events[i].name, command) == 0) {
      coproc_link_args_enter(args);
      s_events[i].cb(args);
      (void)coproc_link_args_exit(args);
      return;
    }
  }
  core_log(CORE_LOG_WARNING, "Coprocessor link: unexpected '%s'\n", command);
  coproc_link_args_enter(args);
  (void)coproc_link_args_exit(args);
}

// ------------------------------------------------------------------- public

void coproc_link_client_init(uart_hal_handle_t uart)
{
  coproc_link_init(&s_link, uart_rpc_init(uart, rx));
}

void coproc_link_client_poll(void)
{
  if (s_link.rpc == NULL || s_suspended) {
    return;
  }
  uart_rpc_rx_poll(s_link.rpc);
  uint64_t now = core_uptime_ms();
  if (now - s_last_tick_ms >= TICK_MS) {
    s_last_tick_ms = now;
    tick();
  }
}

void coproc_link_client_on_event(const char *name, coproc_link_event_cb_t cb)
{
  for (int i = 0; i < MAX_EVENTS; i++) {
    if (s_events[i].name == NULL) {
      s_events[i] = (event_t){ name, cb };
      return;
    }
  }
  core_log(CORE_LOG_ERROR, "ERROR: Coprocessor link: no room for an event handler\n");
}

void coproc_link_client_on_session(coproc_link_session_cb_t cb)
{
  for (int i = 0; i < MAX_SESSION; i++) {
    if (s_session_cbs[i] == NULL) {
      s_session_cbs[i] = cb;
      return;
    }
  }
  core_log(CORE_LOG_ERROR, "ERROR: Coprocessor link: no room for a session callback\n");
}

bool coproc_link_client_up(void)
{
  return s_up;
}

void coproc_link_client_suspend(void)
{
  if (s_suspended) {
    return;
  }
  session_down("suspended for the coprocessor's bootloader");
  s_suspended = true;
  // Nothing waiting will be answered: say so now, not at each timeout.
  for (int i = 0; i < MAX_PENDING; i++) {
    pending_t *p = &s_pending[i];
    if (p->in_use) {
      p->in_use = false;
      if (p->cb != NULL) {
        p->cb(COPROC_LINK_E_STATE, NULL, p->ctx);
      }
    }
  }
}

void coproc_link_client_resume(void)
{
  if (!s_suspended) {
    return;
  }
  s_suspended = false;
  s_next_hello_ms = 0;   // say hello at the next tick
}

bool coproc_link_client_suspended(void)
{
  return s_suspended;
}

const coproc_link_peer_t *coproc_link_client_peer(void)
{
  return &s_peer;
}

void coproc_link_client_clear_loop_max(void)
{
  s_peer.loop_max_us = 0;
  s_peer.poll_max_us = 0;
}

void coproc_link_client_get_stats(coproc_link_stats_t *out)
{
  *out = s_stats;
  out->tx_errors = s_link.tx_errors;
}

QCBOREncodeContext *coproc_link_client_request(const char *name, coproc_link_reply_cb_t cb, void *ctx,
                                           uint32_t timeout_ms)
{
  if (s_link.rpc == NULL || s_suspended) {
    return NULL;   // an image with no coprocessor (a dev kit) never starts the link
  }
  for (int i = 0; i < MAX_PENDING; i++) {
    pending_t *p = &s_pending[i];
    if (!p->in_use) {
      *p = (pending_t){ .in_use = true, .id = s_next_id++, .cb = cb, .ctx = ctx,
                        .deadline_ms = core_uptime_ms() + (timeout_ms != 0 ? timeout_ms : COPROC_LINK_CLIENT_TIMEOUT_MS) };
      s_building = p;
      QCBOREncodeContext *e = coproc_link_begin(&s_link, name);
      QCBOREncode_AddInt64(e, p->id);
      return e;
    }
  }
  core_log(CORE_LOG_WARNING, "Coprocessor link: '%s' not sent, %d requests waiting\n", name, MAX_PENDING);
  return NULL;
}

QCBOREncodeContext *coproc_link_client_message(const char *name)
{
  s_building = NULL;
  return (s_link.rpc != NULL && !s_suspended) ? coproc_link_begin(&s_link, name) : NULL;
}

int coproc_link_client_send(void)
{
  pending_t *p = s_building;
  s_building = NULL;
  if (s_link.rpc == NULL) {
    return -1;
  }
  if (coproc_link_send(&s_link) == 0) {
    return 0;
  }
  core_log(CORE_LOG_ERROR, "Coprocessor link: message too large, not sent\n");
  if (p != NULL) {
    p->in_use = false;
    if (p->cb != NULL) {
      p->cb(COPROC_LINK_E_ARGS, NULL, p->ctx);
    }
  }
  return -1;
}
