// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* coap_server — see coap_server.h. */

#include "coap_server.h"
#include <stdbool.h>
#include <string.h>
#include "core_port.h"
#include "net_port.h"
#include "rpc_frame.h"
#include "log_ring.h"

// -----------------------------------------------------------------------------
//                              Macros and Typedefs
// -----------------------------------------------------------------------------

#define COAP_VERSION              1
#define COAP_TYPE_CON             0
#define COAP_TYPE_NON             1
#define COAP_CODE_GET             0x01
#define COAP_CODE_POST            0x02
#define COAP_CODE_DELETE          0x04
#define COAP_OPTION_URI_PATH      11
#define COAP_OPTION_CONTENT_FORMAT 12
#define COAP_CT_OCTET_STREAM      42
#define COAP_PAYLOAD_MARKER       0xFF
#define COAP_TOKEN_MAX            8

// Worst-case bytes in front of a reply body: 4-byte header, 8-byte token,
// one-byte Content-Format option (2 bytes) and the payload marker.
#define COAP_REPLY_HEADROOM       (4 + COAP_TOKEN_MAX + 2 + 1)

typedef struct {
  uint8_t type;
  uint8_t code;
  uint16_t msg_id;
  uint8_t token_len;
  const uint8_t *token;
  bool has_path;           // at least one Uri-Path option
  bool path_is_rpc;        // Uri-Path is exactly "rpc"
  const uint8_t *payload;
  size_t payload_len;
} coap_request_t;

// -----------------------------------------------------------------------------
//                                Static Variables
// -----------------------------------------------------------------------------

static net_udp_t s_udp = NULL;
static coap_rpc_handler_t s_handler = NULL;
static void *s_handler_ctx = NULL;

// The body is encoded in place at COAP_REPLY_HEADROOM and the header written
// backwards in front of it, so a reply is built without copying the body.
static uint8_t s_tx[COAP_REPLY_HEADROOM + COAP_RPC_RESPONSE_BUFFER_SIZE];

// The last /rpc reply sent, for answering a retransmission. RFC 7252 §4.5: a
// CON request repeated under the same message id must get the response already
// sent for it -- not silence, and not a second run of the command. The gateway
// repeats a request when our reply was lost; dropping the repeat turned one
// lost reply into a failed poll. One slot is enough because the gateway has one
// exchange in flight per node. Keyed on sender, message id and token, and kept
// for EXCHANGE_LIFETIME.
#define COAP_EXCHANGE_LIFETIME_MS (247u * 1000u)

static struct {
  net_addr_t addr;
  uint64_t stored_ms;
  uint16_t msg_id;
  uint8_t token_len;
  uint8_t token[COAP_TOKEN_MAX];
  uint8_t code;
  size_t body_len;
  uint8_t body[COAP_RPC_RESPONSE_BUFFER_SIZE];
  bool valid;
} s_last_reply;

// -----------------------------------------------------------------------------
//                          Static Function Definitions
// -----------------------------------------------------------------------------

// Read an option delta or length nibble with its extension bytes.
// Returns false when the value is malformed or runs off the datagram.
static bool read_option_nibble(uint8_t nibble, const uint8_t **pos, const uint8_t *end, uint32_t *value)
{
  if (nibble < 13) {
    *value = nibble;
  } else if (nibble == 13) {
    if (end - *pos < 1) return false;
    *value = 13U + (*pos)[0];
    *pos += 1;
  } else if (nibble == 14) {
    if (end - *pos < 2) return false;
    *value = 269U + (((uint32_t)(*pos)[0] << 8) | (*pos)[1]);
    *pos += 2;
  } else {
    return false;  // 15 is reserved for the payload marker
  }
  return true;
}

// Parse a datagram. Returns false for anything that is not a well-formed
// CoAP version-1 message; such datagrams are dropped without a reply.
static bool parse_request(const uint8_t *data, size_t len, coap_request_t *req)
{
  if (len < 4) return false;
  if ((data[0] >> 6) != COAP_VERSION) return false;

  req->type = (data[0] >> 4) & 0x3;
  req->token_len = data[0] & 0x0F;
  req->code = data[1];
  req->msg_id = (uint16_t)((data[2] << 8) | data[3]);
  if (req->token_len > COAP_TOKEN_MAX || len < 4U + req->token_len) return false;
  req->token = data + 4;

  req->has_path = false;
  req->path_is_rpc = false;
  req->payload = NULL;
  req->payload_len = 0;

  const uint8_t *pos = data + 4 + req->token_len;
  const uint8_t *end = data + len;
  uint32_t option = 0;
  size_t path_segments = 0;
  bool first_segment_rpc = false;

  while (pos < end) {
    if (*pos == COAP_PAYLOAD_MARKER) {
      pos++;
      if (pos == end) return false;  // a marker must be followed by a payload
      req->payload = pos;
      req->payload_len = (size_t)(end - pos);
      break;
    }
    uint8_t head = *pos++;
    uint32_t delta, opt_len;
    if (!read_option_nibble(head >> 4, &pos, end, &delta)) return false;
    if (!read_option_nibble(head & 0x0F, &pos, end, &opt_len)) return false;
    if ((size_t)(end - pos) < opt_len) return false;
    option += delta;

    if (option == COAP_OPTION_URI_PATH) {
      path_segments++;
      if (path_segments == 1) {
        first_segment_rpc = (opt_len == 3 && memcmp(pos, "rpc", 3) == 0);
      }
    }
    // Every other option is ignored.
    pos += opt_len;
  }

  req->has_path = (path_segments > 0);
  req->path_is_rpc = (path_segments == 1 && first_segment_rpc);
  return true;
}

// Write the header (and Content-Format when there is a body) in front of the
// body already at s_tx + COAP_REPLY_HEADROOM, and send the reply.
static void send_reply(const coap_request_t *req, const net_addr_t *dst, uint16_t dst_port,
                       uint8_t code, size_t body_len)
{
  uint8_t *start = s_tx + COAP_REPLY_HEADROOM;

  if (body_len > 0) {
    *--start = COAP_PAYLOAD_MARKER;
    *--start = COAP_CT_OCTET_STREAM;
    *--start = (uint8_t)((COAP_OPTION_CONTENT_FORMAT << 4) | 1);
  }
  start -= req->token_len;
  memcpy(start, req->token, req->token_len);

  // A CON is answered with a piggybacked ACK on its message id; a NON with a
  // NON, whose message id is ours to pick (left 0, as the SDK server did).
  bool con = (req->type == COAP_TYPE_CON);
  uint16_t msg_id = con ? req->msg_id : 0;
  *--start = (uint8_t)(msg_id & 0xFF);
  *--start = (uint8_t)(msg_id >> 8);
  *--start = code;
  *--start = (uint8_t)((COAP_VERSION << 6) | ((con ? 2 : COAP_TYPE_NON) << 4) | req->token_len);

  size_t total = (size_t)((s_tx + COAP_REPLY_HEADROOM + body_len) - start);
  if (net_udp_sendto(s_udp, dst, dst_port, start, total) != 0) {
    core_log(CORE_LOG_ERROR, "ERROR: CoAP reply send failed (code 0x%02x, %zu bytes)\n",
                  code, total);
  }
}

static bool is_retransmission(const coap_request_t *req, const net_addr_t *src)
{
  return s_last_reply.valid && s_last_reply.msg_id == req->msg_id &&
         s_last_reply.token_len == req->token_len &&
         memcmp(&s_last_reply.addr, src, sizeof(*src)) == 0 &&
         memcmp(s_last_reply.token, req->token, req->token_len) == 0 &&
         core_uptime_ms() - s_last_reply.stored_ms <= COAP_EXCHANGE_LIFETIME_MS;
}

static void cache_reply(const coap_request_t *req, const net_addr_t *src, uint8_t code,
                        const uint8_t *body, size_t body_len)
{
  s_last_reply.addr = *src;
  s_last_reply.stored_ms = core_uptime_ms();
  s_last_reply.msg_id = req->msg_id;
  s_last_reply.token_len = req->token_len;
  memcpy(s_last_reply.token, req->token, req->token_len);
  s_last_reply.code = code;
  s_last_reply.body_len = body_len;
  memcpy(s_last_reply.body, body, body_len);
  s_last_reply.valid = true;
}

// Answer an /rpc request with the reply the protocol produces for it.
static rpc_reply_t answer_rpc(const coap_request_t *req, UsefulBuf body_buf)
{
  if (req->code != COAP_CODE_POST) {
    core_log(CORE_LOG_WARNING, "  Method not allowed (expected POST, got %d)\n", req->code);
    return rpc_reply_bare(RPC_CODE_METHOD_NOT_ALLOWED);
  }
  if (req->payload_len == 0) {
    core_log(CORE_LOG_WARNING, "  No payload received\n");
    return rpc_reply_bare(RPC_CODE_BAD_REQUEST);
  }

  QCBORDecodeContext decoder;
  char command[RPC_COMMAND_MAX_LEN];
  const char *frame_error = rpc_frame_parse(req->payload, req->payload_len, &decoder, command);
  if (frame_error != NULL) {
    return rpc_reply_cbor_string(body_buf, RPC_CODE_BAD_REQUEST, frame_error);
  }

  core_log(CORE_LOG_DEBUG, "CoAP #%d RPC command: %s from remote host\n", req->msg_id, command);
  rpc_reply_t reply = s_handler(command, &decoder, body_buf, s_handler_ctx);
  if (reply.code == RPC_CODE_NONE) {
    core_log(CORE_LOG_ERROR, "ERROR: No reply built for %s\n", command);
    return rpc_reply_bare(RPC_CODE_INTERNAL_ERROR);
  }
  return reply;
}

static void coap_rx_cb(net_udp_t udp, const net_addr_t *src, uint16_t src_port,
                       const uint8_t *data, size_t len, int hop_limit, void *ctx)
{
  (void)udp;
  (void)hop_limit;
  (void)ctx;

  coap_request_t req;
  if (!parse_request(data, len, &req)) {
    return;  // not CoAP we can answer
  }
  // Only requests are answered: empty messages (pings), responses, ACKs and
  // RSTs are the gateway's business, not ours.
  if ((req.type != COAP_TYPE_CON && req.type != COAP_TYPE_NON) ||
      req.code < COAP_CODE_GET || req.code > COAP_CODE_DELETE) {
    return;
  }
  if (!req.has_path) {
    return;
  }

  UsefulBuf body_buf = { s_tx + COAP_REPLY_HEADROOM, COAP_RPC_RESPONSE_BUFFER_SIZE };
  rpc_reply_t reply;

  if (!req.path_is_rpc) {
    reply = rpc_reply_bare(RPC_CODE_NOT_FOUND);
  } else if (is_retransmission(&req, src)) {
    core_log(CORE_LOG_DEBUG, "Retransmitted CoAP RPC request (msg_id=%d), resending the cached reply\n", req.msg_id);
    memcpy(body_buf.ptr, s_last_reply.body, s_last_reply.body_len);
    send_reply(&req, src, src_port, s_last_reply.code, s_last_reply.body_len);
    return;
  } else {
    reply = answer_rpc(&req, body_buf);
  }

  // Builders encode into body_buf; a body a handler kept elsewhere is moved
  // into place, and one that cannot fit a datagram is refused out loud.
  size_t body_len = reply.body.len;
  if (body_len > 0 && reply.body.ptr != body_buf.ptr) {
    if (body_len > body_buf.len) {
      core_log(CORE_LOG_ERROR, "ERROR: RPC reply of %zu bytes exceeds %u\n",
                    body_len, (unsigned)COAP_RPC_RESPONSE_BUFFER_SIZE);
      reply = rpc_reply_bare(RPC_CODE_INTERNAL_ERROR);
      body_len = 0;
    } else {
      memmove(body_buf.ptr, reply.body.ptr, body_len);
    }
  }
  if (req.path_is_rpc) {
    cache_reply(&req, src, reply.code, body_buf.ptr, body_len);
  }
  send_reply(&req, src, src_port, reply.code, body_len);
}

// -----------------------------------------------------------------------------
//                          Public Function Definitions
// -----------------------------------------------------------------------------

int coap_server_init(uint16_t port, coap_rpc_handler_t handler, void *ctx)
{
  if (handler == NULL) {
    core_log(CORE_LOG_ERROR, "ERROR: CoAP RPC handler cannot be NULL\n");
    return -1;
  }
  s_handler = handler;
  s_handler_ctx = ctx;

  core_log(CORE_LOG_INFO, "Initializing CoAP RPC endpoint\n");
  s_udp = net_udp_open(port, 0, coap_rx_cb, NULL);
  if (s_udp == NULL) {
    core_log(CORE_LOG_ERROR, "ERROR: Failed to open CoAP port %u\n", port);
    return -1;
  }
  return 0;
}

int coap_server_reopen(void)
{
  return net_udp_reopen(s_udp);
}
