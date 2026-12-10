// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* log_ring — the node's tokenized log: WARNING and above, as records in a RAM
 * ring that survives a reset, which the gateway reads with `lget`.
 *
 * Beside the text log, not instead of it: core_log() (core_port.h) prints
 * the line through the port and, at WARNING and above, also puts a record of
 * it in the ring. A record is the format's token (FNV-1a over its text), the level
 * and source, the uptime, and the arguments, some 6 to 12 bytes against the
 * line's 60 to 100. The record's layout, the token and the reference decoder
 * are shared/log_record.py; the host tests hold this encoder to it.
 *
 * The ring lives in memory the image keeps across a reset (.noinit), checked
 * by a magic and a CRC over its header and by walking its records, so a
 * crash's last records reach the gateway after the reset. A power-on leaves
 * the memory scrambled and the ring is made anew, with a new ring id.
 *
 * Any task may log: a record is encoded on the caller's stack and copied in
 * under the port's critical section (core_port.h). Before log_ring_init(),
 * records are dropped.
 */
#ifndef LOG_RING_H
#define LOG_RING_H

#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "core_port.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Who logged a record (shared/log_record.py SRC_*): the core, the radio
 *  coprocessor that serves it over the coprocessor link, or the application. */
#define LOG_SRC_CORE   0
#define LOG_SRC_COPROC 1
#define LOG_SRC_APP    2

/** A record's bytes after its length byte, at most (log_record.py RECORD_MAX). */
#define LOG_RING_RECORD_MAX 96
/** A string argument's bytes, at most (log_record.py STR_MAX). */
#define LOG_RING_STR_MAX    32

/** The ring's header, ahead of its records in the memory log_ring_init() is given. */
#define LOG_RING_HEADER_SIZE 32

/**
 * Adopt the ring in @p mem if it holds a valid one (a warm reset), else make
 * it anew, empty, with @p new_id. Call before anything logs at WARNING.
 * @p size includes LOG_RING_HEADER_SIZE.
 * @return true when the ring was adopted.
 */
bool log_ring_init(void *mem, size_t size, uint32_t new_id);

/** FNV-1a over @p len bytes of @p text: the token of a format. */
uint32_t log_ring_token(const char *text, size_t len);

/** Put a record of @p fmt with the arguments in @p ap, whatever the level. */
void log_ring_vput(uint8_t level, uint8_t source, const char *fmt, va_list ap);

/** log_ring_vput() with its arguments in line. */
void log_ring_put(uint8_t level, uint8_t source, const char *fmt, ...);

/**
 * A record built one argument at a time, for a caller whose arguments are not
 * a va_list (nodescale.sys.log). Begin it, add the arguments in the format's
 * order, and commit it; an argument that does not fit marks it truncated and
 * the rest are dropped.
 */
typedef struct {
  uint8_t bytes[1 + LOG_RING_RECORD_MAX];   // the length byte, then the record
  size_t len;                               // bytes used, the length byte included
  bool truncated;
} log_rec_t;

void log_rec_begin(log_rec_t *rec, uint32_t token, uint8_t level, uint8_t source, uint64_t uptime_ms);
void log_rec_int(log_rec_t *rec, int64_t value);
void log_rec_float(log_rec_t *rec, float value);
void log_rec_str(log_rec_t *rec, const char *text, size_t len);
/** The record's format is its text, shown as is: nodescale.sys.log() with no
 *  arguments, whose message may hold a '%' that is not a conversion. */
void log_rec_verbatim(log_rec_t *rec);
/** Finish the record and copy it into the ring. */
void log_rec_commit(log_rec_t *rec);

/** One conversion of a format (log_fmt_next()). */
typedef struct {
  bool star_width;  // a * width: an int argument before the value
  bool star_prec;   // a * precision: an int argument before the value
  int prec;         // a precision written in the format; -1 for none
  char length;      // 'H' hh, 'h', 'l', 'L' ll or long double, 'j', 'z', 't'; 0 for none
} log_conv_t;

/**
 * The next conversion of a format from @p *p, past the literal text and any
 * "%%": returns its letter ('d', 's', ...), or 0 at the format's end, and
 * leaves @p *p past it. The record's arguments follow these, in order.
 */
char log_fmt_next(const char **p, log_conv_t *c);

/** Records put since the ring was made: the sequence number of the next. */
uint32_t log_ring_seq(void);

/** The ring as it stands, for the console (`log`). */
typedef struct {
  uint32_t ring_id;
  uint32_t first;     // the oldest record held
  uint32_t end;       // the record not yet written
  uint32_t used;      // bytes of records held
  uint32_t size;      // bytes of record space
  bool adopted;       // log_ring_init() kept the ring from before the reset
  const char *why;    // else why it made it anew
} log_ring_stats_t;

/** @return false before log_ring_init(). */
bool log_ring_stats(log_ring_stats_t *stats);

/** What log_ring_read() read. */
typedef struct {
  uint32_t ring_id;   // drawn when the ring was made
  uint32_t first;     // the oldest record still in the ring
  uint32_t next;      // the record after the last one copied: the reader's next cursor
  uint32_t end;       // log_ring_seq(): the record not yet written
} log_ring_pos_t;

/**
 * Copy whole records from @p cursor (or from the oldest, when @p cursor is
 * not in the ring) into @p out, up to @p max bytes. Removes nothing.
 * @return the bytes copied.
 */
size_t log_ring_read(uint32_t cursor, uint8_t *out, size_t max, log_ring_pos_t *pos);

#ifdef __cplusplus
}
#endif

#endif /* LOG_RING_H */
