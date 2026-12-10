// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

#ifndef UART_RPC_H
#define UART_RPC_H

#include <stdint.h>
#include <stddef.h>
#include "qcbor/qcbor.h"
#include "uart_hal.h"
#include "uart_frame.h"

// The sizes. An image whose link carries larger messages names, in
// UART_RPC_SIZES, a header that sets them, for every file it compiles (the
// link to the coprocessor's: core/coproc_link/coproc_link_sizes.h). Without one, the
// defaults here and in uart_sender.c and uart_rpc.c.
#ifdef UART_RPC_SIZES
#include UART_RPC_SIZES
#endif

// Max size for a COBS *encoded* frame.
// This must be large enough to hold the largest payload + CRC + COBS overhead.
#ifndef MAX_COBS_FRAME_SIZE
#define MAX_COBS_FRAME_SIZE 300
#endif
#define CRC_SIZE UART_FRAME_CRC_SIZE

// Define a function pointer type for the RPC handler.
// This callback will be invoked by the RPC layer when a valid command is received.
// It receives a QCBOR decode context to parse the arguments.
typedef void (*rpc_handler_t)(const char *command, QCBORDecodeContext *args_decoder);

typedef struct {
    uart_hal_handle_t uart_handle;
    rpc_handler_t handler;
    size_t frame_buffer_idx;
    uint32_t frame_start_ms;                    // Timestamp of first byte in current partial frame
    uint8_t frame_buffer[MAX_COBS_FRAME_SIZE];  // Raw COBS received frame
} uart_rpc_context_t;

/**
 * @brief Initializes the UART RPC module.
 *
 * @param[in] uart_handle The UART handle to use for communication.
 * @param[in] handler The application-provided function to handle incoming RPC calls.
 * @return A pointer to the initialized UART RPC context, or NULL on failure.
 */

uart_rpc_context_t *uart_rpc_init(uart_hal_handle_t uart_handle, rpc_handler_t handler);

/**
 * @brief Polls the UART RX buffer for incoming RPC messages.
 *
 * This function should be called periodically to check for new messages.
 *
 * @param[in] context The UART RPC context.
 */
void uart_rpc_rx_poll(uart_rpc_context_t *context);

/**
 * @brief Decodes an incoming CBOR payload and dispatches the RPC call.
 *
 * This function is intended to be called by the UART receiver/framing layer
 * when a complete, CRC-validated CBOR message has been received.
 *
 * @param[in] context The UART RPC context.
 * @param[in] payload Pointer to the buffer containing the CBOR message.
 * @param[in] length  Length of the CBOR message in bytes.
 * @return 0 on success, non-zero on failure.
 */
int uart_rpc_decode_and_dispatch(uart_rpc_context_t *context, const uint8_t *payload, size_t length);

/**
 * @brief Encodes and sends an RPC command with integer arguments.
 *
 * This is an example RPC sending function. A real-world application might
 * have several such functions for different argument types or use a more
 * generic approach with QCBOREncode functions.
 *
 * @param[in] context The UART RPC context.
 * @param[in] command The name of the remote function to call.
 * @param[in] args    An array of 64-bit integer arguments.
 * @param[in] num_args The number of arguments in the array.
 * @return 0 on success, non-zero on failure.
 */
int uart_rpc_send_command_int_args(uart_rpc_context_t *context, const char *command, const int64_t *args, size_t num_args);

/**
 * @brief Encodes and sends an RPC command with float arguments.
 *
 * @param[in] context The UART RPC context.
 * @param[in] command The name of the remote function to call.
 * @param[in] args    An array of float arguments.
 * @param[in] num_args The number of arguments in the array.
 * @return 0 on success, non-zero on failure.
 */
int uart_rpc_send_command_float_args(uart_rpc_context_t *context, const char *command, const float *args, size_t num_args);

/**
 * @brief Decodes integer arguments from an RPC arguments array.
 *
 * This function reads integer arguments from the QCBOR decoder context.
 * It expects the decoder to be positioned at the start of an arguments array.
 *
 * @param[in] args_decoder The QCBOR decoder context positioned at arguments array.
 * @param[out] args Buffer to store the decoded integer arguments.
 * @param[in] max_args Maximum number of arguments that can be stored in the buffer.
 * @param[out] num_args_decoded Pointer to store the actual number of arguments decoded.
 * @return 0 on success, non-zero on failure.
 */
int uart_rpc_decode_int_args(QCBORDecodeContext *args_decoder, int64_t *args, size_t max_args, size_t *num_args_decoded);

/**
 * @brief Decodes float arguments from an RPC arguments array.
 *
 * This function reads float arguments from the QCBOR decoder context.
 * It expects the decoder to be positioned at the start of an arguments array.
 *
 * @param[in] args_decoder The QCBOR decoder context positioned at arguments array.
 * @param[out] args Buffer to store the decoded float arguments.
 * @param[in] max_args Maximum number of arguments that can be stored in the buffer.
 * @param[out] num_args_decoded Pointer to store the actual number of arguments decoded.
 * @return 0 on success, non-zero on failure.
 */
int uart_rpc_decode_float_args(QCBORDecodeContext *args_decoder, float *args, size_t max_args, size_t *num_args_decoded);


#endif // UART_RPC_H
