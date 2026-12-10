// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* tftp_get — a TFTP read (RFC 1350) on net_port, so on any mesh.
 *
 * One file at a time from the gateway's tftpd-hpa, with the options it
 * negotiates: blksize (RFC 2348) so a block fills one minimum-MTU datagram,
 * tsize (RFC 2349) so the receiver knows the exact size before the first
 * block, and timeout (RFC 2349), the server's retransmit interval. The bytes
 * go to a sink in order, block by block; the client keeps nothing. It is
 * event driven, on the application task.
 *
 * Loss is recovered the way tftpd-hpa expects: a lost DATA or ACK is resent by
 * the server after its timeout, and the client answers a repeated block with
 * its ACK again. The server ignores a repeated ACK (the Sorcerer's Apprentice
 * rule), so the client never resends one unprompted. A lost RRQ is resent by
 * the client. Application task only (core_port.h).
 */

#ifndef TFTP_GET_H
#define TFTP_GET_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "net_port.h"

#ifdef __cplusplus
extern "C" {
#endif

#define TFTP_GET_PORT           69
#define TFTP_GET_FILENAME_MAX   64
/* 1228 + 4 (TFTP) + 8 (UDP) + 40 (IPv6) = 1280, the IPv6 minimum MTU: one
 * block per unfragmented IPv6 packet. A multiple of 4, as the slot writes. */
#define TFTP_GET_BLKSIZE        1228

typedef enum {
  TFTP_GET_OK,            /* the whole file was delivered */
  TFTP_GET_NOT_FOUND,     /* the server has no such file */
  TFTP_GET_REMOTE_ERROR,  /* the server sent another error */
  TFTP_GET_NO_ANSWER,     /* no answer to the request */
  TFTP_GET_STALLED,       /* the transfer stopped part way */
  TFTP_GET_REFUSED,       /* the sink refused the file or a block */
  TFTP_GET_NO_SOCKET,     /* no UDP endpoint could be opened */
  TFTP_GET_ABORTED,       /* tftp_get_abort() */
} tftp_get_result_t;

typedef struct {
  /** The transfer is starting: @p size is the file's size from tsize, 0 if
   *  the server did not say. @return false to refuse the file. */
  bool (*on_start)(uint32_t size, void *ctx);
  /** The next block, in order, at byte @p offset. @p last marks the final
   *  one. @return false to stop the transfer. */
  bool (*on_block)(uint32_t offset, const uint8_t *data, size_t len, bool last, void *ctx);
  /** Called once when the transfer ends, never from inside tftp_get_start(). */
  void (*on_done)(tftp_get_result_t result, void *ctx);
} tftp_get_sink_t;

/**
 * Fetch @p filename from @p server.
 * @param timeout_s The server's retransmit interval to ask for, 1 to 255 s.
 * @return false if a transfer is already running or the name is too long;
 *         on_done is then never called.
 */
bool tftp_get_start(const net_addr_t *server, const char *filename, uint8_t timeout_s,
                    const tftp_get_sink_t *sink, void *ctx);

/** End the running transfer, telling the server; on_done gets ABORTED. */
void tftp_get_abort(void);

bool tftp_get_active(void);

const char *tftp_get_result_name(tftp_get_result_t result);

typedef struct {
  bool active;
  char filename[TFTP_GET_FILENAME_MAX];
  uint32_t size;           /* tsize, 0 if unknown */
  uint32_t received;       /* bytes delivered to the sink */
  uint16_t blksize;        /* negotiated */
  uint32_t requests;       /* RRQs sent this transfer */
  uint32_t dup_blocks;     /* blocks the server sent again (an ACK or the block was lost) */
  uint32_t stray;          /* datagrams from a stranger or out of sequence */
  uint64_t start_ms;
  uint64_t end_ms;         /* 0 while active */
  tftp_get_result_t last;  /* the last transfer's result */
} tftp_get_status_t;

void tftp_get_get_status(tftp_get_status_t *out);

#ifdef __cplusplus
}
#endif

#endif /* TFTP_GET_H */
