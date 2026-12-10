// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* coap_server — the node's one CoAP endpoint: POST /rpc over net_port UDP.
 *
 * A deliberately small CoAP (RFC 7252) server that answers exactly what the
 * gateway sends and nothing else:
 *
 *   - a confirmable request is answered with a piggybacked ACK carrying the
 *     same message id and token; a non-confirmable one with a NON (message id
 *     0); ACK, RST, empty (ping) and response messages are ignored;
 *   - a request with no Uri-Path is ignored; any path but "rpc" gets 4.04;
 *   - on /rpc, a repeat of the previous request (same source address, message
 *     id and token) is answered with the reply it got the first time, not
 *     re-run: a CON retransmission means the gateway lost our ACK, and a verb
 *     may not be idempotent;
 *   - then a method other than POST gets 4.05, an empty payload 4.00, a
 *     malformed [verb, [args]] frame 4.00 with the reason as a CBOR string;
 *   - otherwise the handler's reply goes out with Content-Format 42 when it
 *     has a body.
 *
 * The handler runs inline in the application task, where the request arrives,
 * and its reply is sent before the next datagram is read: nothing waits on
 * another task. A reply body up to COAP_RPC_RESPONSE_BUFFER_SIZE always fits
 * the datagram, because header space is reserved beside it. No blockwise
 * transfer, no observe, no resource discovery.
 */

#ifndef COAP_SERVER_H
#define COAP_SERVER_H

#include <stdint.h>
#include "qcbor/qcbor_decode.h"
#include "rpc_reply.h"

#ifdef __cplusplus
extern "C" {
#endif

#define COAP_SERVER_PORT  5683

/**
 * Answer one /rpc request. @p args is positioned at the args array; the body
 * is encoded into @p buf. A reply of RPC_CODE_NONE is answered 5.00.
 */
typedef rpc_reply_t (*coap_rpc_handler_t)(const char *command, QCBORDecodeContext *args,
                                          UsefulBuf buf, void *ctx);

/**
 * Open the server's UDP endpoint on @p port.
 * @return 0 on success, negative on failure.
 */
int coap_server_init(uint16_t port, coap_rpc_handler_t handler, void *ctx);

/** Rebuild the server's socket (after a rejoin). @return 0 on success. */
int coap_server_reopen(void);

#ifdef __cplusplus
}
#endif

#endif /* COAP_SERVER_H */
