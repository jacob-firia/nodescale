// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* node_proto — the node side of the gateway protocol.
 *
 * Discovery and registration over UDP, then RPC over CoAP:
 *
 *   gateway -> node  UDP 2112  ["advertisement", [hash8, utc_ms, status_word, window_s]]
 *   node -> gateway  UDP 2113  ["register", [link_mac, device_id]]   (EUI-64s)
 *   gateway -> node  CoAP POST /rpc  [verb, [args]]   verbs: fget get cmd cmore lget tst
 *
 * An advertisement carrying a new hash (a new or restarted gateway) drops the
 * data-model diff snapshot, so the next get is a full report, and schedules a
 * registration at a random point inside the advertised window so a field of
 * nodes does not answer at once. The first RPC request afterwards proves the
 * gateway can reach the node: registration is then confirmed and the same
 * gateway's later advertisements are only counted — while contact holds. The
 * confirmation lapses when the link goes down, and once both of the gateway's
 * clocks have run out (node_contact.h: 100 s without an advertisement AND
 * 10 min without a request); the next advertisement then registers again.
 *
 * Everything device specific reaches this module through node_proto_hooks_t;
 * the network through net_port.h. It runs in the application task only.
 */

#ifndef NODE_PROTO_H
#define NODE_PROTO_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "qcbor/qcbor_decode.h"
#include "net_port.h"
#include "rpc_reply.h"

#ifdef __cplusplus
extern "C" {
#endif

#define NODE_PROTO_ADVERTISE_PORT  2112
#define NODE_PROTO_REGISTER_PORT   2113

/** Longest remote CLI line `cmd` accepts, including the terminating NUL. */
#define NODE_PROTO_CLI_LINE_MAX    128

/** `lget`'s records when the request names no limit, and the most it sends
 *  (GatewayProtocol.md 4.6): as `cmore`'s chunk by default, since large
 *  frames are lost at two Wi-SUN hops; at most what fits one reply with its
 *  envelope. */
#define LGET_DEFAULT_BYTES  384
#define LGET_MAX_BYTES      (COAP_RPC_RESPONSE_BUFFER_SIZE - 64)
/** Largest remote CLI response buffered for `cmd`/`cmore` paging. */
#define NODE_PROTO_CLI_RESPONSE_MAX  2048

/**
 * What the device plugs into the protocol. Any hook may be NULL: the event is
 * then ignored, and a verb whose hook is missing answers like an unknown verb.
 */
typedef struct {
  /** Advertisement received: the gateway's multicast status word. */
  void (*on_gateway_status)(uint64_t status_word);
  /** Advertisement received: the gateway's UTC time, ms since the epoch. */
  void (*on_time_sync)(uint64_t utc_ms);
  /** A new gateway is being registered with; its address as text. */
  void (*on_gateway_address)(const char *address);
  /** The gateway's first request since registration was (re)armed: it has
   *  our registration and is polling us. */
  void (*on_registered)(void);
  /**
   * A get/fget wrote properties of the data model. @p written_mask holds the
   * featureMask bits of the sets written to. The gateway re-sends a value on
   * every poll until the node reports it back, so this can repeat for a value
   * that did not change; handlers must be idempotent. Runs in the application
   * task once the reply is built, with the data model's lock still held: keep
   * it short, and it may take the lock again (it is recursive).
   */
  void (*on_props_written)(uint32_t written_mask);
  /**
   * A get/fget wrote to guarded groups (data_model.h): @p guard_mask holds
   * the guards whose new candidate the application is to be asked about
   * (data_model_take_guard_mask()). Same task and lock as on_props_written.
   */
  void (*on_guards_pending)(uint32_t guard_mask);
  /**
   * The unit's identity, sent in `register` after the link's MAC, so the
   * gateway keeps one record for the unit whichever mesh it is on. NULL: the
   * link's MAC is the unit's.
   */
  void (*device_id)(uint8_t id[8]);
  /**
   * `cmd`: run @p line, writing the NUL-terminated response into @p out. A
   * command that answers later calls node_proto_cli_defer() before it
   * returns, and node_proto_cli_answer() with the text once it has it.
   */
  void (*cli_exec)(char *line, char *out, size_t out_len);
  /**
   * Gateway polls (get/fget) serviced without an advertisement arriving before
   * the listen socket is presumed deaf and rebuilt. 0 disables the check.
   */
  uint32_t max_polls_without_broadcast;
} node_proto_hooks_t;

/** Advertisement and registration statistics, for diagnostics. */
typedef struct {
  char gateway_ip[40];         // Gateway IPv6 address string
  uint64_t mcast_status_word;  // Last multicast status word
  bool confirmed;              // Registration confirmed
  uint32_t adv_count;          // Total advertisements received
  uint32_t last_update_ms;     // Time since last advertisement (ms); since boot if none yet
  uint32_t last_request_ms;    // Time since last inbound request (ms); since boot if none yet
  uint32_t interval_min_ms;    // Minimum interval between updates
  uint32_t interval_max_ms;    // Maximum interval between updates
  uint32_t interval_last_ms;   // Last interval between updates
  uint64_t interval_sum_ms;    // Sum of intervals (for average)
  uint32_t adv_socket_reopens; // Times the advertisement UDP socket was rebuilt (reconnect recovery)
} node_proto_stats_t;

/**
 * Start listening for advertisements and serving RPC (CoAP, port 5683).
 * @p hooks is copied.
 * @return 0 on success, negative on failure.
 */
int node_proto_init(const node_proto_hooks_t *hooks);

/** Feed a link-state change (from net_port's link callback). */
void node_proto_link_changed(net_link_state_t state, bool rejoined);

/**
 * Answer one RPC request.
 *
 * @param command The verb (from rpc_frame_parse)
 * @param args    Decoder positioned at the args array
 * @param buf     Where the reply body is encoded (one datagram's payload)
 */
rpc_reply_t node_proto_rpc(const char *command, QCBORDecodeContext *args, UsefulBuf buf);

/**
 * True once a gateway request has followed our registration, and only while
 * contact holds: false again after the link goes down, once both contact
 * clocks have run out (node_contact.h), and when an advertisement carries a
 * new gateway hash. A false value makes the next advertisement re-send
 * registration.
 */
bool node_proto_is_registered(void);

void node_proto_get_stats(node_proto_stats_t *stats);

/**
 * The gateway as the node last heard it: its status word and both contact
 * clocks (node_contact.h). The core does not interpret the word's bits; an
 * application does.
 */
typedef struct {
  bool heard;                  // an advertisement has arrived since boot
  uint64_t status_word;        // the last advertisement's status word; 0 until heard
  uint32_t adv_age_ms;         // since the last advertisement; since boot if none yet
  uint32_t request_age_ms;     // since the last inbound request; since boot if none yet
} node_proto_contact_t;

/**
 * Read node_proto_contact_t. Unlike the rest of this module, any task may call
 * it: the values it reads change inside core_crit_enter(), so a reader in
 * another task (the Python VM's) never sees half of one.
 */
void node_proto_contact(node_proto_contact_t *out);

/**
 * From inside the cli_exec hook: the command answers later. `cmd` and each
 * `cmore` then answer an empty chunk with more set, which the gateway takes as
 * "ask again", until node_proto_cli_answer(). Returns the token to answer
 * with. Application task only, as is node_proto_cli_answer().
 */
uint32_t node_proto_cli_defer(void);

/**
 * The deferred command's answer: @p text follows what it printed before it
 * deferred, on its own line. Dropped when a newer `cmd` has replaced it.
 */
void node_proto_cli_answer(uint32_t token, const char *text);

/** Reset the interval statistics (time of last contact and the reopen tally persist). */
void node_proto_reset_stats(void);

#ifdef __cplusplus
}
#endif

#endif /* NODE_PROTO_H */
