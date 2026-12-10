// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* rpc_frame — the [name, [args]] CBOR envelope every gateway message uses.
 *
 * The advertisement (UDP) and every RPC request (CoAP) share this framing:
 * a CBOR array whose first element is the verb as a text string and whose
 * second is an array of arguments.
 */

#ifndef RPC_FRAME_H
#define RPC_FRAME_H

#include <stddef.h>
#include <stdint.h>
#include "qcbor/qcbor_decode.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Longest verb, including the terminating NUL. */
#define RPC_COMMAND_MAX_LEN  64

/**
 * Parse the envelope of one message.
 *
 * On success @p decoder is left positioned at the args array (not yet
 * entered) and @p command holds the NUL-terminated verb. The decoder reads
 * @p data in place, so @p data must outlive its use.
 *
 * @return NULL on success, otherwise a short reason the frame was rejected
 *         (also the text the RPC channel answers a malformed request with).
 */
const char *rpc_frame_parse(const uint8_t *data, size_t len, QCBORDecodeContext *decoder,
                            char command[RPC_COMMAND_MAX_LEN]);

#ifdef __cplusplus
}
#endif

#endif /* RPC_FRAME_H */
