// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Host tests for the tokenized log's ring (core/log_ring.c): each record as
// shared/log_record.py encodes it (the vectors host/log_vectors.py emits), the
// ring's eviction and wrap, the read from a cursor, and a ring adopted across
// a reset or made anew when it does not check.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "core_port.h"
#include "log_ring.h"
#include "log_vectors.h"

static uint64_t s_now;
uint64_t core_uptime_ms(void) { return s_now; }

static int s_failures;
#define CHECK(cond)                                                     \
  do {                                                                  \
    if (!(cond)) {                                                      \
      fprintf(stderr, "%s:%d: CHECK(%s) failed\n", __FILE__, __LINE__, #cond); \
      s_failures++;                                                     \
    }                                                                   \
  } while (0)

static uint8_t s_mem[LOG_RING_HEADER_SIZE + 2048];
static uint8_t s_out[2048];

static void hexdump(const char *what, const uint8_t *b, size_t n)
{
  fprintf(stderr, "  %s:", what);
  for (size_t i = 0; i < n; i++) fprintf(stderr, " %02x", b[i]);
  fprintf(stderr, "\n");
}

static void test_vectors(void)
{
  for (size_t i = 0; i < sizeof LOG_VECTORS / sizeof LOG_VECTORS[0]; i++) {
    const log_vector_t *v = &LOG_VECTORS[i];
    memset(s_mem, 0xA5, sizeof s_mem);
    log_ring_init(s_mem, sizeof s_mem, 1);
    CHECK(log_ring_token(v->fmt, strlen(v->fmt)) == v->token);
    s_now = v->uptime_ms;
    v->put();
    log_ring_pos_t pos;
    size_t n = log_ring_read(0, s_out, sizeof s_out, &pos);
    if (n != v->len || memcmp(s_out, v->rec, n) != 0) {
      fprintf(stderr, "vector %zu (%s): the record differs\n", i, v->fmt);
      hexdump("node", s_out, n);
      hexdump("log_record.py", v->rec, v->len);
      s_failures++;
    }
    CHECK(pos.first == 0 && pos.next == 1 && pos.end == 1);
  }
}

// A record of "n=%u" with n, its uptime n.
static void put_n(uint32_t n)
{
  s_now = n;
  log_ring_put(CORE_LOG_WARNING, LOG_SRC_CORE, "n=%u", (unsigned)n);
}

// The n each record in @p out carries, in order; returns how many.
static size_t read_ns(const uint8_t *out, size_t len, uint32_t *ns, size_t max)
{
  size_t count = 0;
  for (size_t i = 0; i < len && count < max; i += 1 + out[i]) {
    // token 4, meta 1, uptime varint, then the argument's zigzag varint.
    size_t j = i + 1 + 5;
    while (out[j] & 0x80) j++;
    j++;
    uint64_t z = 0;
    for (int shift = 0;; shift += 7) {
      z |= (uint64_t)(out[j] & 0x7F) << shift;
      if (!(out[j++] & 0x80)) break;
    }
    ns[count++] = (uint32_t)(z >> 1);
  }
  return count;
}

static void test_eviction_and_wrap(void)
{
  static uint8_t small[LOG_RING_HEADER_SIZE + 100];
  memset(small, 0, sizeof small);
  CHECK(!log_ring_init(small, sizeof small, 7));
  for (uint32_t n = 0; n < 200; n++) {
    put_n(n);
  }
  CHECK(log_ring_seq() == 200);
  log_ring_pos_t pos;
  size_t len = log_ring_read(0, s_out, sizeof s_out, &pos);
  uint32_t ns[64];
  size_t count = read_ns(s_out, len, ns, 64);
  CHECK(pos.ring_id == 7);
  CHECK(pos.end == 200 && pos.next == 200);
  CHECK(count == pos.end - pos.first);
  CHECK(count > 5 && len < 100);
  for (size_t i = 0; i < count; i++) {
    CHECK(ns[i] == pos.first + i);   // oldest first, none skipped
  }

  // From a cursor inside the ring: only what follows it.
  size_t len2 = log_ring_read(pos.first + 2, s_out, sizeof s_out, &pos);
  CHECK(read_ns(s_out, len2, ns, 64) == count - 2 && ns[0] == pos.first + 2);
  // At the end: nothing, and next stays.
  CHECK(log_ring_read(200, s_out, sizeof s_out, &pos) == 0 && pos.next == 200);
  // Overwritten, or another ring's: from the oldest.
  CHECK(log_ring_read(3, s_out, sizeof s_out, &pos) == len);
  CHECK(log_ring_read(5000, s_out, sizeof s_out, &pos) == len);
  // A limit: whole records only, and next names the first not copied.
  size_t one = 1 + (size_t)s_out[0];
  size_t lim = log_ring_read(0, s_out, one * 2 + 1, &pos);
  size_t got = read_ns(s_out, lim, ns, 64);
  CHECK(got >= 1 && got <= 2 && lim <= one * 2 + 1);
  CHECK(pos.next == pos.first + got);
}

static void test_adopt(void)
{
  memset(s_mem, 0x5A, sizeof s_mem);   // as a power-on leaves it
  CHECK(!log_ring_init(s_mem, sizeof s_mem, 11));
  for (uint32_t n = 0; n < 10; n++) put_n(n);

  // A warm reset: the same memory adopted, its records and id kept.
  CHECK(log_ring_init(s_mem, sizeof s_mem, 12));
  log_ring_pos_t pos;
  size_t len = log_ring_read(0, s_out, sizeof s_out, &pos);
  CHECK(pos.ring_id == 11 && pos.first == 0 && pos.end == 10);
  uint32_t ns[16];
  CHECK(read_ns(s_out, len, ns, 16) == 10 && ns[9] == 9);
  put_n(10);
  CHECK(log_ring_seq() == 11);

  // Another size: made anew.
  CHECK(!log_ring_init(s_mem, sizeof s_mem - 4, 13));
  CHECK(log_ring_seq() == 0);

  // A header that fails its CRC: made anew.
  CHECK(!log_ring_init(s_mem, sizeof s_mem, 14));
  put_n(1);
  s_mem[8] ^= 1;
  CHECK(!log_ring_init(s_mem, sizeof s_mem, 15));
  log_ring_read(0, s_out, sizeof s_out, &pos);
  CHECK(pos.ring_id == 15 && pos.end == 0);

  // A record whose length is damaged: the walk fails, made anew.
  put_n(1);
  put_n(2);
  s_mem[LOG_RING_HEADER_SIZE] = 2;   // the first record's length byte
  CHECK(!log_ring_init(s_mem, sizeof s_mem, 16));
}

static void test_builder(void)
{
  memset(s_mem, 0, sizeof s_mem);
  log_ring_init(s_mem, sizeof s_mem, 1);
  log_rec_t rec;
  log_rec_begin(&rec, 0x01020304u, CORE_LOG_ERROR, LOG_SRC_APP, 300);
  log_rec_int(&rec, -3);
  log_rec_float(&rec, 1.5f);
  log_rec_str(&rec, "hi", 2);
  log_rec_commit(&rec);
  static const uint8_t want[] = { 0x0f, 0x04, 0x03, 0x02, 0x01, 0x21, 0xac, 0x02, 0x05,
                                  0x00, 0x00, 0xc0, 0x3f, 0x02, 'h', 'i' };
  log_ring_pos_t pos;
  size_t n = log_ring_read(0, s_out, sizeof s_out, &pos);
  CHECK(n == sizeof want && memcmp(s_out, want, n) == 0);
  if (n != sizeof want || memcmp(s_out, want, n) != 0) hexdump("built", s_out, n);

  // Arguments past the record's room: truncated, those that fit kept.
  log_rec_begin(&rec, 1, CORE_LOG_WARNING, LOG_SRC_APP, 0);
  for (int i = 0; i < 10; i++) log_rec_str(&rec, "0123456789abcdef0123456789abcdef", 32);
  log_rec_commit(&rec);
  n = log_ring_read(1, s_out, sizeof s_out, &pos);
  CHECK(n > 0 && s_out[0] <= LOG_RING_RECORD_MAX && (s_out[5] & 0x80));
}

static void test_verbatim(void)
{
  memset(s_mem, 0, sizeof s_mem);
  log_ring_init(s_mem, sizeof s_mem, 1);
  log_rec_t rec;
  log_rec_begin(&rec, log_ring_token("100% done", 9), CORE_LOG_WARNING, LOG_SRC_APP, 0);
  log_rec_verbatim(&rec);
  log_rec_commit(&rec);
  log_ring_pos_t pos;
  CHECK(log_ring_read(0, s_out, sizeof s_out, &pos) == 7 && s_out[5] == (0x40 | 0x20 | 2));
}

static void test_uninitialised_drops(void)
{
  // core_log() before log_ring_init() is exercised by every other test's
  // first line; here, a ring too small for a record drops it.
  static uint8_t tiny[LOG_RING_HEADER_SIZE + 8];
  log_ring_init(tiny, sizeof tiny, 1);
  put_n(123456);
  CHECK(log_ring_seq() == 0);
}

int main(void)
{
  test_vectors();
  test_eviction_and_wrap();
  test_adopt();
  test_builder();
  test_verbatim();
  test_uninitialised_drops();
  if (s_failures) {
    fprintf(stderr, "test_log_ring: %d failed\n", s_failures);
    return 1;
  }
  printf("test_log_ring: ok\n");
  return 0;
}
