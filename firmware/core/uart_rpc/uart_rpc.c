// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

#include "uart_rpc.h"
#include "uart_hal.h"
#include "uart_sender.h" // Assumes a module to handle COBS encoding and UART TX
#include "uart_receiver.h"
#include "crc16.h"
#include "qcbor/qcbor.h"
#include "qcbor/qcbor_spiffy_decode.h"
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

// Buffer for encoding outgoing RPC messages.
#ifndef RPC_ENCODE_BUFFER_SIZE
#define RPC_ENCODE_BUFFER_SIZE 256
#endif
static uint8_t encode_buffer[RPC_ENCODE_BUFFER_SIZE + 2];  // Add room for CRC16



/**
 * @brief Initializes the UART RPC module.
 */
uart_rpc_context_t *uart_rpc_init(uart_hal_handle_t uart_handle, rpc_handler_t handler) {
    uart_rpc_context_t *context = malloc(sizeof(uart_rpc_context_t));
    if (context != NULL) {
        context->uart_handle = uart_handle;
        context->handler = handler;
        context->frame_buffer_idx = 0;
        uart_receiver_init(context);
    }
    return context;
}

void uart_rpc_rx_poll(uart_rpc_context_t *context) {
    uart_receiver_process(context);
}

/**
 * @brief Decodes an incoming CBOR payload and dispatches the RPC call.
 */
int uart_rpc_decode_and_dispatch(uart_rpc_context_t *context, const uint8_t *payload, size_t length) {
    if (context->handler == NULL) {
        uart_hal_log_err("RPC: handler not initialized");
        return -1;
    }

    QCBORDecodeContext decoder_context;
    QCBORItem item;
    UsefulBufC command_buf;

    // Initialize the decoder with the received payload.
    QCBORDecode_Init(&decoder_context, (UsefulBufC){payload, length}, QCBOR_DECODE_MODE_NORMAL);

    // The expected format is a 2-element array: ["command", [arg1, arg2, ...]]
    QCBORDecode_EnterArray(&decoder_context, &item);
    if (QCBORDecode_GetError(&decoder_context) != QCBOR_SUCCESS) {
        uart_hal_log_err("RPC: expected top-level array");
        return -1;
    }

    // First element: command string
    QCBORDecode_GetTextString(&decoder_context, &command_buf);
     if (QCBORDecode_GetError(&decoder_context) != QCBOR_SUCCESS) {
        uart_hal_log_err("RPC: failed to decode command string");
        return -1;
    }

    // Create a null-terminated string for the command
    char command_str[64]; // Assuming max command length
    if (command_buf.len < sizeof(command_str)) {
        memcpy(command_str, command_buf.ptr, command_buf.len);
        command_str[command_buf.len] = '\0';

        // The next item is the arguments array. We pass the decoder context
        // to the handler so it can extract the arguments as needed.
        context->handler(command_str, &decoder_context);

    } else {
        uart_hal_log_err("RPC: command string too long");
        return -1;
    }

    // Exit the main array before finishing
    QCBORDecode_ExitArray(&decoder_context);

    // The handler is responsible for decoding the rest of the items.
    // We just check for final decoding errors here.
    QCBORError err = QCBORDecode_Finish(&decoder_context);
    if (err != QCBOR_SUCCESS) {
        uart_hal_log_err("RPC: CBOR decode finish error");
        return -1;
    }

    return 0;
}

/**
 * @brief Encodes and sends an RPC command with integer arguments.
 */
int uart_rpc_send_command_int_args(uart_rpc_context_t *context, const char *command, const int64_t *args, size_t num_args) {
    QCBOREncodeContext encoder_context;
    UsefulBuf encode_useful_buf = {encode_buffer, RPC_ENCODE_BUFFER_SIZE};

    // Initialize the encoder.
    QCBOREncode_Init(&encoder_context, encode_useful_buf);

    // Start the main 2-element array.
    QCBOREncode_OpenArray(&encoder_context);

    // Add the command string.
    QCBOREncode_AddSZString(&encoder_context, command);

    // Open the arguments array.
    QCBOREncode_OpenArray(&encoder_context);
    for (size_t i = 0; i < num_args; i++) {
        QCBOREncode_AddInt64(&encoder_context, args[i]);
    }
    // Close the arguments array.
    QCBOREncode_CloseArray(&encoder_context);

    // Close the main array.
    QCBOREncode_CloseArray(&encoder_context);

    // Finish encoding to get the final payload.
    UsefulBufC final_payload;
    QCBORError err = QCBOREncode_Finish(&encoder_context, &final_payload);

    if (err != QCBOR_SUCCESS) {
        uart_hal_log_err("RPC TX: CBOR int-args encode error");
        return -1;
    }

    // Pass the payload to the sender for CRC, COBS encoding, and transmission.
    uart_send_packet(context->uart_handle, (uint8_t *)final_payload.ptr, final_payload.len);

    return 0;
}

/**
 * @brief Encodes and sends an RPC command with float arguments.
 */
int uart_rpc_send_command_float_args(uart_rpc_context_t *context, const char *command, const float *args, size_t num_args) {
    QCBOREncodeContext encoder_context;
    UsefulBuf encode_useful_buf = {encode_buffer, RPC_ENCODE_BUFFER_SIZE};

    // Initialize the encoder.
    QCBOREncode_Init(&encoder_context, encode_useful_buf);

    // Start the main 2-element array.
    QCBOREncode_OpenArray(&encoder_context);

    // Add the command string.
    QCBOREncode_AddSZString(&encoder_context, command);

    // Open the arguments array.
    QCBOREncode_OpenArray(&encoder_context);
    for (size_t i = 0; i < num_args; i++) {
        QCBOREncode_AddDouble(&encoder_context, (double)args[i]);
    }
    // Close the arguments array.
    QCBOREncode_CloseArray(&encoder_context);

    // Close the main array.
    QCBOREncode_CloseArray(&encoder_context);

    // Finish encoding to get the final payload.
    UsefulBufC final_payload;
    QCBORError err = QCBOREncode_Finish(&encoder_context, &final_payload);

    if (err != QCBOR_SUCCESS) {
        uart_hal_log_err("RPC TX: CBOR float-args encode error");
        return -1;
    }

    // Pass the payload to the sender for CRC, COBS encoding, and transmission.
    uart_send_packet(context->uart_handle, (uint8_t *)final_payload.ptr, final_payload.len);

    return 0;
}

/**
 * @brief Decodes integer arguments from an RPC arguments array.
 */
int uart_rpc_decode_int_args(QCBORDecodeContext *args_decoder, int64_t *args, size_t max_args, size_t *num_args_decoded) {
    QCBORItem item;
    size_t count = 0;

    if (num_args_decoded != NULL) {
        *num_args_decoded = 0;
    }

    // Enter the arguments array
    QCBORDecode_EnterArray(args_decoder, &item);
    if (QCBORDecode_GetError(args_decoder) != QCBOR_SUCCESS) {
        uart_hal_log_err("RPC: failed to enter int args array");
        return -1;
    }

    // Read integer arguments
    while (count < max_args) {
        int64_t value = 0;
        QCBORDecode_GetInt64(args_decoder, &value);
        
        QCBORError err = QCBORDecode_GetAndResetError(args_decoder);
        if (err == QCBOR_ERR_HIT_END || err == QCBOR_ERR_NO_MORE_ITEMS) {
            break;
        } else if (err != QCBOR_SUCCESS) {
            uart_hal_log_err("RPC: failed to decode int argument");
            QCBORDecode_ExitArray(args_decoder);
            return -1;
        }

        args[count] = value;
        count++;
    }

    // Exit the arguments array
    QCBORDecode_ExitArray(args_decoder);

    if (num_args_decoded != NULL) {
        *num_args_decoded = count;
    }

    return 0;
}

/**
 * @brief Decodes float arguments from an RPC arguments array.
 */
int uart_rpc_decode_float_args(QCBORDecodeContext *args_decoder, float *args, size_t max_args, size_t *num_args_decoded) {
    QCBORItem item;
    size_t count = 0;

    if (num_args_decoded != NULL) {
        *num_args_decoded = 0;
    }

    // Enter the arguments array
    QCBORDecode_EnterArray(args_decoder, &item);
    if (QCBORDecode_GetError(args_decoder) != QCBOR_SUCCESS) {
        uart_hal_log_err("RPC: failed to enter float args array");
        return -1;
    }

    // Read float arguments
    while (count < max_args) {
        QCBORError err = QCBORDecode_GetNext(args_decoder, &item);
        
        if (err == QCBOR_ERR_HIT_END || err == QCBOR_ERR_NO_MORE_ITEMS || 
            item.uDataType == QCBOR_TYPE_BREAK) {
            // End of array reached
            break;
        } else if (err != QCBOR_SUCCESS) {
            uart_hal_log_err("RPC: failed to decode float argument");
            QCBORDecode_ExitArray(args_decoder);
            return -1;
        }

        // Convert different numeric types to float
        if (item.uDataType == QCBOR_TYPE_DOUBLE) {
            args[count] = (float)item.val.dfnum;
        } else if (item.uDataType == QCBOR_TYPE_FLOAT) {
            args[count] = item.val.fnum;
        } else if (item.uDataType == QCBOR_TYPE_INT64) {
            args[count] = (float)item.val.int64;
        } else if (item.uDataType == QCBOR_TYPE_UINT64) {
            args[count] = (float)item.val.uint64;
        } else {
            uart_hal_log_err("RPC: unexpected type for float argument");
            QCBORDecode_ExitArray(args_decoder);
            return -1;
        }

        count++;
    }

    // Exit the arguments array
    QCBORDecode_ExitArray(args_decoder);

    if (num_args_decoded != NULL) {
        *num_args_decoded = count;
    }

    return 0;
}


