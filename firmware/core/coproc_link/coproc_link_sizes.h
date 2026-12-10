// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The coprocessor link's message size, and uart_rpc's buffer sizes derived from it.
 *
 * An image that carries the coprocessor link names this header in UART_RPC_SIZES for
 * every file it compiles, so uart_rpc.h sizes the receiver's frame buffer
 * (part of uart_rpc_context_t) the same in each of them, and both chips agree. */

#ifndef COPROC_LINK_SIZES_H
#define COPROC_LINK_SIZES_H

/* The largest CBOR message: a whole IPv6 datagram (1280 bytes, the minimum
 * MTU) with its udp_rx envelope. */
#define COPROC_LINK_MAX_PAYLOAD   1400
#define COPROC_LINK_MAX_DATAGRAM  1280

/* uart_sender's limit: a message and its CRC. */
#ifndef MAX_PAYLOAD_SIZE
#define MAX_PAYLOAD_SIZE (COPROC_LINK_MAX_PAYLOAD + 2)
#endif
/* The receiver's frame buffer: one frame of MAX_PAYLOAD_SIZE COBS-encoded
 * (1408 bytes, without its delimiter), and 2 to spare. Existing devices and
 * tools may hold frames to the same limit, so it stays 1410. */
#ifndef MAX_COBS_FRAME_SIZE
#define MAX_COBS_FRAME_SIZE 1410
#endif

#endif /* COPROC_LINK_SIZES_H */
