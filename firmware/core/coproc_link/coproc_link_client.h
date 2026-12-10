// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* coproc_link_client — the main SoC's end of the link (coproc_link.h).
 *
 * Requests carry an id and a timeout; the reply, or COPROC_LINK_E_TIMEOUT, comes
 * back to the caller's callback. Events go to the handler registered for
 * their name. A session starts with `hello`, at boot and whenever the
 * coprocessor starts again (its boot event, or its uptime going backwards
 * in a ping reply), and session callbacks then replay what the coprocessor
 * should be doing:
 * the network, its endpoints, BLE. A ping every COPROC_LINK_CLIENT_PING_MS keeps
 * watch; COPROC_LINK_CLIENT_PINGS_LOST unanswered ones end the session.
 *
 * Application task only (core_port.h), like every other core module.
 */

#ifndef COPROC_LINK_CLIENT_H
#define COPROC_LINK_CLIENT_H

#include <stdbool.h>
#include <stdint.h>
#include "coproc_link.h"
#include "uart_rpc/uart_hal.h"

#ifdef __cplusplus
extern "C" {
#endif

#define COPROC_LINK_CLIENT_TIMEOUT_MS   1000   /* a request's default timeout */
#define COPROC_LINK_CLIENT_PING_MS      2000
#define COPROC_LINK_CLIENT_PINGS_LOST      3

/**
 * A reply. On COPROC_LINK_OK @p results sits at the first result, inside the
 * reply's args array (read with coproc_link_get_*(); leave the array to the
 * client). On an error, including COPROC_LINK_E_TIMEOUT, @p results is NULL.
 */
typedef void (*coproc_link_reply_cb_t)(int64_t status, QCBORDecodeContext *results, void *ctx);

/** An event's arguments, the decoder inside its args array. */
typedef void (*coproc_link_event_cb_t)(QCBORDecodeContext *args);

/** The session came up (@p up, after hello's reply) or went down. */
typedef void (*coproc_link_session_cb_t)(bool up);

/** What the coprocessor said in hello's reply, and in its latest ping reply. */
typedef struct {
  float version;        /* node.fwCoprocCur */
  uint8_t eui64[8];     /* its link MAC on Thread */
  uint32_t uptime_s;
  uint32_t reset_cause; /* its reset cause at boot (EMU_RSTCAUSE on the reference port) */
  uint32_t heap_size;   /* its heap, bytes; 0 until the first ping */
  uint32_t heap_used;
  uint32_t heap_peak;   /* high watermark since its boot */
  uint8_t antenna;      /* the 2.4 GHz antenna port in use */
  uint32_t loop_max_us; /* its longest AppMain handler since coproc_link_client_clear_loop_max() */
  uint32_t poll_max_us; /* its longest loop poll (the link's I/O), the same */
} coproc_link_peer_t;

typedef struct {
  uint32_t sessions;    /* hello replies */
  uint32_t coproc_boots;  /* coprocessor starts seen (boot events, uptime going back) */
  uint32_t timeouts;    /* requests with no reply in time */
  uint32_t rx_events;   /* events received */
  uint32_t tx_errors;   /* messages too large to send */
} coproc_link_stats_t;

/** Start the link on @p uart and say hello. An image with no coprocessor
 *  never calls it: requests then return NULL and the session never comes up. */
void coproc_link_client_init(uart_hal_handle_t uart);

/** Read what has arrived, and run the timeouts, hello and ping. Call from
 *  the application task's loop, every few ms. */
void coproc_link_client_poll(void);

/** Handle events named @p name (one handler per name, a few names). */
void coproc_link_client_on_event(const char *name, coproc_link_event_cb_t cb);

/** Be told when a session starts or ends (a few callbacks). */
void coproc_link_client_on_session(coproc_link_session_cb_t cb);

/** A session is up: hello has been answered and pings are. */
bool coproc_link_client_up(void);

/**
 * Hand the UART to the coprocessor's serial bootloader (its DFU): the session
 * ends (its callbacks run), every waiting request gets COPROC_LINK_E_STATE, and
 * until coproc_link_client_resume() nothing is read or sent, and requests and
 * messages return NULL. The bootloader resets its idle timeout on every frame
 * it hears, so the link's hello must not reach it.
 */
void coproc_link_client_suspend(void);

/** Take the UART back: a session starts again with hello. */
void coproc_link_client_resume(void);

bool coproc_link_client_suspended(void);

/** The coprocessor as of the session's hello; zeros before the first. */
const coproc_link_peer_t *coproc_link_client_peer(void);

void coproc_link_client_get_stats(coproc_link_stats_t *out);

/** Start the coprocessor's loop_max_us over. */
void coproc_link_client_clear_loop_max(void);

/**
 * Start a request: its id is written; add the arguments, then
 * coproc_link_client_send(). @p cb (may be NULL) gets the reply within
 * @p timeout_ms (0: COPROC_LINK_CLIENT_TIMEOUT_MS). Returns NULL, and calls
 * nothing, when COPROC_LINK_CLIENT_MAX_PENDING requests are already waiting.
 */
QCBOREncodeContext *coproc_link_client_request(const char *name, coproc_link_reply_cb_t cb, void *ctx,
                                           uint32_t timeout_ms);

/** Start a message that gets no reply (udp_send, hang). */
QCBOREncodeContext *coproc_link_client_message(const char *name);

/** Send what coproc_link_client_request() or _message() began.
 *  @return 0, or -1 when it did not fit (a request's callback then gets
 *  COPROC_LINK_E_ARGS). */
int coproc_link_client_send(void);

#ifdef __cplusplus
}
#endif

#endif /* COPROC_LINK_CLIENT_H */
