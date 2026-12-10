// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* RPC reply — what a node answers to one gateway request, before any transport.
 *
 * A reply is a CoAP response code plus an optional CBOR body. Builders encode
 * the body into a caller-supplied buffer and return a view of it; the transport
 * (the CoAP server) wraps that view in a datagram. Keeping the reply
 * transport-free is what lets the data model, the RPC verbs and the CLI paging
 * be shared by every network stack a node can run on.
 */

#ifndef RPC_REPLY_H
#define RPC_REPLY_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "qcbor/UsefulBuf.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Response codes, as the CoAP class.detail byte the gateway reads.
 * RPC_CODE_NONE means "send nothing": the builder could not produce a reply
 * and the request goes unanswered, exactly as a dropped datagram would. */
#define RPC_CODE_NONE                 0x00u
#define RPC_CODE_CHANGED              0x44u  /* 2.04 */
#define RPC_CODE_VALID                0x43u  /* 2.03 */
#define RPC_CODE_CONTENT              0x45u  /* 2.05 */
#define RPC_CODE_BAD_REQUEST          0x80u  /* 4.00 */
#define RPC_CODE_NOT_FOUND            0x84u  /* 4.04 */
#define RPC_CODE_METHOD_NOT_ALLOWED   0x85u  /* 4.05 */
#define RPC_CODE_INTERNAL_ERROR       0xA0u  /* 5.00 */
#define RPC_CODE_SERVICE_UNAVAILABLE  0xA3u  /* 5.03 */

/* Largest reply body a node sends: one CoAP datagram's payload.
 *
 * A build may supply this on the compiler command line (-D). The host-side SIL
 * does so to compile a second responder with a deliberately small buffer, which
 * is the only way to reach the oversized-reply path without inventing a payload
 * larger than any role can actually produce. No-op for every real firmware
 * build; none of them predefine it. */
#ifndef COAP_RPC_RESPONSE_BUFFER_SIZE
#define COAP_RPC_RESPONSE_BUFFER_SIZE  1024
#endif

/* Maximum text bytes carried in a single remote-CLI reply chunk.
 *
 * A `cmd`/`cmore` reply is delivered in chunks so a long CLI response can be
 * pulled across several single-datagram exchanges. Kept conservatively below
 * the practical single-datagram payload once the array envelope and CoAP
 * overhead are counted. */
#define CLI_CHUNK_TEXT_LEN  384

typedef struct {
  uint8_t code;     /* RPC_CODE_*; RPC_CODE_NONE drops the request */
  UsefulBufC body;  /* CBOR body; NULLUsefulBufC for a bare code */
} rpc_reply_t;

/** A reply carrying only a code. */
rpc_reply_t rpc_reply_bare(uint8_t code);

/** A reply whose body is one CBOR text string (NULL text encodes ""). */
rpc_reply_t rpc_reply_cbor_string(UsefulBuf buf, uint8_t code, const char *text);

/**
 * A chunked remote-CLI reply: CBOR array [seq, more, text].
 *
 * The gateway pulls further chunks with the `cmore` verb until `more` is false,
 * then reassembles the text. `text` need not be null-terminated; exactly
 * `text_len` bytes are encoded.
 */
rpc_reply_t rpc_reply_cli_chunk(UsefulBuf buf, uint8_t code, uint32_t seq, bool more,
                                const char *text, size_t text_len);

#ifdef __cplusplus
}
#endif

#endif /* RPC_REPLY_H */
