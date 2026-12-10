// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* RPC reply builders — see rpc_reply.h. */

#include "rpc_reply.h"
#include "qcbor/qcbor_encode.h"
#include "log_ring.h"

rpc_reply_t rpc_reply_bare(uint8_t code)
{
  rpc_reply_t reply = { .code = code, .body = NULLUsefulBufC };
  return reply;
}

rpc_reply_t rpc_reply_cbor_string(UsefulBuf buf, uint8_t code, const char *text)
{
  QCBOREncodeContext ctx;
  UsefulBufC encoded;

  QCBOREncode_Init(&ctx, buf);
  QCBOREncode_AddSZString(&ctx, (text != NULL) ? text : "");
  QCBORError err = QCBOREncode_Finish(&ctx, &encoded);
  if (err != QCBOR_SUCCESS) {
    core_log(CORE_LOG_ERROR, "ERROR: CBOR encoding failed (error: %d)\n", err);
    return rpc_reply_bare(RPC_CODE_NONE);
  }
  rpc_reply_t reply = { .code = code, .body = encoded };
  return reply;
}

rpc_reply_t rpc_reply_cli_chunk(UsefulBuf buf, uint8_t code, uint32_t seq, bool more,
                                const char *text, size_t text_len)
{
  QCBOREncodeContext ctx;
  UsefulBufC encoded;

  QCBOREncode_Init(&ctx, buf);
  QCBOREncode_OpenArray(&ctx);
  QCBOREncode_AddUInt64(&ctx, seq);
  QCBOREncode_AddBool(&ctx, more);
  UsefulBufC text_buf = { text, (text != NULL) ? text_len : 0 };
  QCBOREncode_AddText(&ctx, text_buf);
  QCBOREncode_CloseArray(&ctx);

  QCBORError err = QCBOREncode_Finish(&ctx, &encoded);
  if (err != QCBOR_SUCCESS) {
    core_log(CORE_LOG_ERROR, "ERROR: CLI chunk CBOR encoding failed (error: %d)\n", err);
    return rpc_reply_bare(RPC_CODE_NONE);
  }
  rpc_reply_t reply = { .code = code, .body = encoded };
  return reply;
}
