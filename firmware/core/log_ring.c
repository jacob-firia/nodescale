// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* log_ring — the node's tokenized log (log_ring.h; the record is
 * shared/log_record.py). */
#include "log_ring.h"

#include <string.h>

#include "core_port.h"
#include "ota/crc32.h"

#define RING_MAGIC     0x4C4F4752u   // "RGOL"
#define FNV_OFFSET     0x811C9DC5u
#define FNV_PRIME      0x01000193u

#define META_LEVEL_MASK 0x07u
#define META_SRC_SHIFT  4
#define META_SRC_MASK   0x30u
#define META_VERBATIM   0x40u
#define META_TRUNCATED  0x80u

// The token (4), the meta byte (1) and at least one byte of uptime.
#define RECORD_MIN 6

typedef struct {
  uint32_t magic;
  uint32_t ring_id;
  uint32_t size;    // bytes of record space after the header
  uint32_t tail;    // offset of the oldest record
  uint32_t head;    // offset the next record goes at
  uint32_t first;   // sequence number of the record at tail
  uint32_t next;    // sequence number of the next record
  uint32_t crc;     // CRC-32 over the fields above
} ring_hdr_t;

_Static_assert(sizeof(ring_hdr_t) == LOG_RING_HEADER_SIZE, "LOG_RING_HEADER_SIZE");

static ring_hdr_t *s_hdr;    // NULL until log_ring_init()
static uint8_t *s_data;
static const char *s_why = "not started";   // why init made the ring anew; NULL when it kept it

// ------------------------------------------------------------- the ring

static uint32_t hdr_crc(const ring_hdr_t *h)
{
  return crc32_update(0, h, offsetof(ring_hdr_t, crc));
}

static uint8_t byte_at(uint32_t off)
{
  return s_data[off % s_hdr->size];
}

static uint32_t used(void)
{
  return (s_hdr->head + s_hdr->size - s_hdr->tail) % s_hdr->size;
}

// The records from tail end exactly at head, each a plausible length.
static bool records_walk(void)
{
  uint32_t off = s_hdr->tail;
  uint32_t total = 0;
  uint32_t want = used();
  for (uint32_t seq = s_hdr->first; seq != s_hdr->next; seq++) {
    uint32_t n = byte_at(off);
    if (n < RECORD_MIN || n > LOG_RING_RECORD_MAX) {
      return false;
    }
    total += 1 + n;
    if (total > want) {
      return false;
    }
    off = (off + 1 + n) % s_hdr->size;
  }
  return total == want;
}

bool log_ring_init(void *mem, size_t size, uint32_t new_id)
{
  ring_hdr_t *h = (ring_hdr_t *)mem;
  s_data = (uint8_t *)mem + LOG_RING_HEADER_SIZE;
  uint32_t space = (uint32_t)(size - LOG_RING_HEADER_SIZE);
  s_hdr = h;
  if (h->magic != RING_MAGIC) {
    s_why = "no ring in memory";
  } else if (h->crc != hdr_crc(h)) {
    s_why = "the header failed its CRC";
  } else if (h->size != space || h->tail >= space || h->head >= space) {
    s_why = "the header's sizes did not fit";
  } else if (!records_walk()) {
    s_why = "the records did not walk";
  } else {
    s_why = NULL;
    return true;
  }
  memset(h, 0, sizeof *h);
  h->magic = RING_MAGIC;
  h->ring_id = new_id;
  h->size = space;
  h->crc = hdr_crc(h);
  return false;
}

// Copy one encoded record (length byte first) in, evicting the oldest until
// it fits. One byte stays free, so head == tail means empty.
static void ring_put(const uint8_t *rec, size_t len)
{
  if (s_hdr == NULL || len < 1 + RECORD_MIN || len > s_hdr->size - 1) {
    return;
  }
  uint32_t state = core_crit_enter();
  while (s_hdr->size - 1 - used() < len) {
    s_hdr->tail = (s_hdr->tail + 1 + byte_at(s_hdr->tail)) % s_hdr->size;
    s_hdr->first++;
  }
  uint32_t off = s_hdr->head;
  uint32_t run = s_hdr->size - off;
  if (run >= len) {
    memcpy(s_data + off, rec, len);
  } else {
    memcpy(s_data + off, rec, run);
    memcpy(s_data, rec + run, len - run);
  }
  s_hdr->head = (uint32_t)((off + len) % s_hdr->size);
  s_hdr->next++;
  s_hdr->crc = hdr_crc(s_hdr);
  core_crit_exit(state);
}

bool log_ring_stats(log_ring_stats_t *stats)
{
  memset(stats, 0, sizeof *stats);
  if (s_hdr == NULL) {
    return false;
  }
  uint32_t state = core_crit_enter();
  stats->ring_id = s_hdr->ring_id;
  stats->first = s_hdr->first;
  stats->end = s_hdr->next;
  stats->used = used();
  stats->size = s_hdr->size;
  stats->adopted = s_why == NULL;
  stats->why = s_why;
  core_crit_exit(state);
  return true;
}

uint32_t log_ring_seq(void)
{
  return s_hdr != NULL ? s_hdr->next : 0;
}

size_t log_ring_read(uint32_t cursor, uint8_t *out, size_t max, log_ring_pos_t *pos)
{
  memset(pos, 0, sizeof *pos);
  if (s_hdr == NULL) {
    return 0;
  }
  uint32_t state = core_crit_enter();
  pos->ring_id = s_hdr->ring_id;
  pos->first = s_hdr->first;
  pos->end = s_hdr->next;
  // A cursor outside [first, next] (another ring's, or one overwritten): from
  // the oldest. Compared as distances, so a wrapped sequence number holds.
  uint32_t seq = s_hdr->first;
  uint32_t off = s_hdr->tail;
  if (cursor - s_hdr->first <= s_hdr->next - s_hdr->first) {
    for (; seq != cursor; seq++) {
      off = (off + 1 + byte_at(off)) % s_hdr->size;
    }
  }
  size_t copied = 0;
  for (; seq != s_hdr->next; seq++) {
    size_t n = 1 + (size_t)byte_at(off);
    if (copied + n > max) {
      break;
    }
    for (size_t i = 0; i < n; i++) {
      out[copied + i] = byte_at(off + (uint32_t)i);
    }
    copied += n;
    off = (off + (uint32_t)n) % s_hdr->size;
  }
  pos->next = seq;
  core_crit_exit(state);
  return copied;
}

// ------------------------------------------------------------- a record

uint32_t log_ring_token(const char *text, size_t len)
{
  uint32_t h = FNV_OFFSET;
  for (size_t i = 0; i < len; i++) {
    h = (h ^ (uint8_t)text[i]) * FNV_PRIME;
  }
  return h;
}

static size_t varint(uint8_t *out, uint64_t v)
{
  size_t n = 0;
  do {
    uint8_t b = v & 0x7F;
    v >>= 7;
    out[n++] = b | (v ? 0x80 : 0);
  } while (v);
  return n;
}

// Append @p len bytes, or mark the record truncated and append nothing more.
static void rec_append(log_rec_t *rec, const uint8_t *piece, size_t len)
{
  if (rec->truncated || rec->len + len > sizeof rec->bytes) {
    rec->truncated = true;
    return;
  }
  memcpy(rec->bytes + rec->len, piece, len);
  rec->len += len;
}

void log_rec_begin(log_rec_t *rec, uint32_t token, uint8_t level, uint8_t source, uint64_t uptime_ms)
{
  rec->len = 1;
  rec->truncated = false;
  uint8_t head[4 + 1 + 10];
  head[0] = (uint8_t)token;
  head[1] = (uint8_t)(token >> 8);
  head[2] = (uint8_t)(token >> 16);
  head[3] = (uint8_t)(token >> 24);
  head[4] = (uint8_t)((level & META_LEVEL_MASK) | ((source << META_SRC_SHIFT) & META_SRC_MASK));
  size_t n = 5 + varint(head + 5, uptime_ms);
  rec_append(rec, head, n);
}

void log_rec_int(log_rec_t *rec, int64_t value)
{
  uint8_t b[10];
  uint64_t z = ((uint64_t)value << 1) ^ (uint64_t)(value >> 63);
  rec_append(rec, b, varint(b, z));
}

void log_rec_float(log_rec_t *rec, float value)
{
  uint32_t u;
  memcpy(&u, &value, sizeof u);
  uint8_t b[4] = { (uint8_t)u, (uint8_t)(u >> 8), (uint8_t)(u >> 16), (uint8_t)(u >> 24) };
  rec_append(rec, b, sizeof b);
}

void log_rec_str(log_rec_t *rec, const char *text, size_t len)
{
  if (len > LOG_RING_STR_MAX) {
    len = LOG_RING_STR_MAX;
  }
  uint8_t b[1 + LOG_RING_STR_MAX];
  size_t n = varint(b, len);
  memcpy(b + n, text, len);
  rec_append(rec, b, n + len);
}

void log_rec_verbatim(log_rec_t *rec)
{
  rec->bytes[5] |= META_VERBATIM;
}

void log_rec_commit(log_rec_t *rec)
{
  if (rec->truncated) {
    rec->bytes[5] |= META_TRUNCATED;
  }
  rec->bytes[0] = (uint8_t)(rec->len - 1);
  ring_put(rec->bytes, rec->len);
}

char log_fmt_next(const char **p, log_conv_t *c)
{
  const char *s = *p;
  for (;;) {
    while (*s != '\0' && *s != '%') s++;
    if (*s == '\0') {
      *p = s;
      return 0;
    }
    s++;
    if (*s == '%') {
      s++;
      continue;
    }
    break;
  }
  memset(c, 0, sizeof *c);
  c->prec = -1;
  while (*s == '-' || *s == '+' || *s == ' ' || *s == '#' || *s == '0') s++;
  if (*s == '*') { c->star_width = true; s++; }
  while (*s >= '0' && *s <= '9') s++;
  if (*s == '.') {
    s++;
    if (*s == '*') {
      c->star_prec = true;
      s++;
    } else {
      c->prec = 0;
      while (*s >= '0' && *s <= '9') c->prec = c->prec * 10 + (*s++ - '0');
    }
  }
  if (*s == 'h') { c->length = 'h'; s++; if (*s == 'h') { c->length = 'H'; s++; } }
  else if (*s == 'l') { c->length = 'l'; s++; if (*s == 'l') { c->length = 'L'; s++; } }
  else if (*s == 'j' || *s == 'z' || *s == 't' || *s == 'L') { c->length = *s++; }
  char conv = *s;
  if (conv != '\0') s++;
  *p = s;
  return conv;
}

static int64_t signed_arg(va_list *ap, char length)
{
  switch (length) {
    case 'l': return va_arg(*ap, long);
    case 'L': return va_arg(*ap, long long);
    case 'j': return va_arg(*ap, intmax_t);
    case 'z': return (int64_t)va_arg(*ap, size_t);
    case 't': return va_arg(*ap, ptrdiff_t);
    case 'h': return (short)va_arg(*ap, int);
    case 'H': return (signed char)va_arg(*ap, int);
    default:  return va_arg(*ap, int);
  }
}

static int64_t unsigned_arg(va_list *ap, char length)
{
  switch (length) {
    case 'l': return (int64_t)va_arg(*ap, unsigned long);
    case 'L': return (int64_t)va_arg(*ap, unsigned long long);
    case 'j': return (int64_t)va_arg(*ap, uintmax_t);
    case 'z': return (int64_t)va_arg(*ap, size_t);
    case 't': return (int64_t)va_arg(*ap, ptrdiff_t);
    case 'h': return (unsigned short)va_arg(*ap, unsigned int);
    case 'H': return (unsigned char)va_arg(*ap, unsigned int);
    default:  return va_arg(*ap, unsigned int);
  }
}

void log_ring_vput(uint8_t level, uint8_t source, const char *fmt, va_list ap)
{
  if (s_hdr == NULL) {
    return;
  }
  log_rec_t rec;
  log_rec_begin(&rec, log_ring_token(fmt, strlen(fmt)), level, source, core_uptime_ms());
  va_list args;
  va_copy(args, ap);
  const char *p = fmt;
  for (;;) {
    log_conv_t c;
    char conv = log_fmt_next(&p, &c);
    if (conv == '\0') {
      break;
    }
    if (c.star_width) {
      log_rec_int(&rec, va_arg(args, int));
    }
    int prec = c.prec;
    if (c.star_prec) {
      prec = va_arg(args, int);
      log_rec_int(&rec, prec);
    }
    switch (conv) {
      case 'd': case 'i':
        log_rec_int(&rec, signed_arg(&args, c.length));
        break;
      case 'u': case 'x': case 'X': case 'o':
        log_rec_int(&rec, unsigned_arg(&args, c.length));
        break;
      case 'c':
        log_rec_int(&rec, va_arg(args, int));
        break;
      case 'p':
        log_rec_int(&rec, (int64_t)(uintptr_t)va_arg(args, void *));
        break;
      case 'f': case 'F': case 'e': case 'E': case 'g': case 'G': case 'a': case 'A':
        log_rec_float(&rec, (float)(c.length == 'L' ? (double)va_arg(args, long double)
                                                   : va_arg(args, double)));
        break;
      case 's': {
        const char *s = va_arg(args, const char *);
        if (s == NULL) {
          s = "(null)";
        }
        size_t limit = prec >= 0 && prec < LOG_RING_STR_MAX ? (size_t)prec : LOG_RING_STR_MAX;
        size_t n = 0;
        while (n < limit && s[n] != '\0') n++;
        log_rec_str(&rec, s, n);
        break;
      }
      default:   // %n and anything printf does not know: stop, as the arguments no longer line up
        rec.truncated = true;
        break;
    }
    if (rec.truncated) {
      break;
    }
  }
  va_end(args);
  log_rec_commit(&rec);
}

void log_ring_put(uint8_t level, uint8_t source, const char *fmt, ...)
{
  va_list ap;
  va_start(ap, fmt);
  log_ring_vput(level, source, fmt, ap);
  va_end(ap);
}

void core_log_emit(uint8_t level, const char *fmt, ...)
{
  va_list ap;
  va_start(ap, fmt);
  if (level <= CORE_LOG_WARNING) {
    log_ring_vput(level, LOG_SRC_CORE, fmt, ap);
  }
  core_log_vprint(level, fmt, ap);
  va_end(ap);
}
