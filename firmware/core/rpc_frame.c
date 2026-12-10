// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* rpc_frame — see rpc_frame.h. */

#include "rpc_frame.h"
#include <string.h>
#include "log_ring.h"

const char *rpc_frame_parse(const uint8_t *data, size_t len, QCBORDecodeContext *decoder,
                            char command[RPC_COMMAND_MAX_LEN])
{
  QCBORItem item;
  QCBORError cbor_err;
  UsefulBufC input_buf = { data, len };

  QCBORDecode_Init(decoder, input_buf, QCBOR_DECODE_MODE_NORMAL);

  // Expect an array at the top level: [funcname, [args]]
  cbor_err = QCBORDecode_GetNext(decoder, &item);
  if (cbor_err != QCBOR_SUCCESS) {
    core_log(CORE_LOG_ERROR, "ERROR: Failed to decode CBOR message (error: %d)\n", cbor_err);
    return "CBOR decode error";
  }

  if (item.uDataType != QCBOR_TYPE_ARRAY) {
    core_log(CORE_LOG_ERROR, "ERROR: Expected CBOR array, got type %d\n", item.uDataType);
    return "Expected CBOR array";
  }

  if (item.val.uCount < 2) {
    core_log(CORE_LOG_ERROR, "ERROR: RPC array must have at least 2 elements [funcname, args]\n");
    return "Invalid RPC format";
  }

  // Get the function name (first element)
  cbor_err = QCBORDecode_GetNext(decoder, &item);
  if (cbor_err != QCBOR_SUCCESS) {
    core_log(CORE_LOG_ERROR, "ERROR: Failed to decode function name (error: %d)\n", cbor_err);
    return "Function name decode error";
  }

  if (item.uDataType != QCBOR_TYPE_TEXT_STRING) {
    core_log(CORE_LOG_ERROR, "ERROR: Expected string for function name, got type %d\n", item.uDataType);
    return "Function name must be string";
  }

  size_t func_name_len = item.val.string.len;
  if (func_name_len >= RPC_COMMAND_MAX_LEN) {
    core_log(CORE_LOG_ERROR, "ERROR: Function name too long (%zu bytes, max %d)\n",
                  func_name_len, RPC_COMMAND_MAX_LEN - 1);
    return "Function name too long";
  }

  memcpy(command, item.val.string.ptr, func_name_len);
  command[func_name_len] = '\0';

  // Peek the arguments array (second element); the handler enters it.
  cbor_err = QCBORDecode_PeekNext(decoder, &item);
  if (cbor_err != QCBOR_SUCCESS) {
    core_log(CORE_LOG_ERROR, "ERROR: Failed to decode arguments (error: %d)\n", cbor_err);
    return "Arguments decode error";
  }

  if (item.uDataType != QCBOR_TYPE_ARRAY) {
    core_log(CORE_LOG_ERROR, "ERROR: Expected array for arguments, got type %d\n", item.uDataType);
    return "Arguments must be array";
  }

  // The handler is not required to consume every argument, so the caller
  // must not QCBORDecode_Finish() on its behalf: an unconsumed array would
  // report QCBOR_ERR_ARRAY_OR_MAP_UNCONSUMED for a well-formed request.
  return NULL;
}
