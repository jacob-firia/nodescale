// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* A bundle in transit expanded into the bundle (bundle_z.h). */

#include "bundle_z.h"

#include <stdlib.h>
#include <string.h>

#include "LzmaDec.h"
#include "crc32.h"

/* The decoder produces at most this much per call, so a step's time follows
 * the bytes asked of it. */
#define CALL_OUT   1024u
/* Output gathered into whole words for the slot's writes. */
#define OUT_BUF    256u

static void *heap_alloc(ISzAllocPtr p, size_t size)
{
  (void)p;
  return malloc(size);
}

static void heap_free(ISzAllocPtr p, void *address)
{
  (void)p;
  free(address);
}

static const ISzAlloc s_alloc = { heap_alloc, heap_free };

static struct {
  bool active;
  CLzmaDec dec;
  const uint8_t *src;
  uint32_t src_len;
  uint32_t in;          /* stream bytes consumed, from the header's end */
  uint32_t size;        /* the bundle's */
  uint32_t expect_crc;
  uint32_t out;         /* bundle bytes produced */
  uint32_t crc;
  uint32_t flushed;     /* bundle bytes handed to write */
  uint32_t buf_len;
  bundle_z_write_fn write;
  const char *why;
} s_z;

static uint8_t s_buf[OUT_BUF] __attribute__((aligned(4)));

const char *bundle_z_why(void)
{
  return s_z.why != NULL ? s_z.why : "";
}

void bundle_z_end(void)
{
  if (s_z.active) {
    LzmaDec_FreeProbs(&s_z.dec, &s_alloc);
    free(s_z.dec.dic);
    s_z.dec.dic = NULL;
  }
  s_z.active = false;
}

bool bundle_z_begin(const uint8_t *src, uint32_t len, const bundle_z_t *z, bundle_z_write_fn write)
{
  bundle_z_end();
  memset(&s_z, 0, sizeof s_z);
  uint8_t props[LZMA_PROPS_SIZE] = { z->props, (uint8_t)z->dict, (uint8_t)(z->dict >> 8), (uint8_t)(z->dict >> 16),
                                     (uint8_t)(z->dict >> 24) };
  LzmaDec_Construct(&s_z.dec);
  if (LzmaDec_AllocateProbs(&s_z.dec, props, LZMA_PROPS_SIZE, &s_alloc) != SZ_OK) {
    s_z.why = "no heap for the decoder";
    return false;
  }
  s_z.dec.dic = malloc(z->dict);
  if (s_z.dec.dic == NULL) {
    LzmaDec_FreeProbs(&s_z.dec, &s_alloc);
    s_z.why = "no heap for the dictionary";
    return false;
  }
  s_z.dec.dicBufSize = z->dict;
  LzmaDec_Init(&s_z.dec);
  s_z.active = true;
  s_z.src = src + BUNDLE_Z_HEADER_LEN;
  s_z.src_len = len - BUNDLE_Z_HEADER_LEN;
  s_z.size = z->size;
  s_z.expect_crc = z->crc;
  s_z.write = write;
  return true;
}

static bool flush(void)
{
  uint32_t n = (s_z.buf_len + 3u) & ~3u;
  memset(s_buf + s_z.buf_len, 0xFF, n - s_z.buf_len);
  if (n != 0 && !s_z.write(s_z.flushed, s_buf, n)) {
    s_z.why = "the slot write failed";
    return false;
  }
  s_z.flushed += s_z.buf_len;
  s_z.buf_len = 0;
  return true;
}

static bool emit(const uint8_t *p, uint32_t n)
{
  s_z.crc = crc32_update(s_z.crc, p, n);
  while (n > 0) {
    uint32_t take = OUT_BUF - s_z.buf_len;
    if (take > n) {
      take = n;
    }
    memcpy(s_buf + s_z.buf_len, p, take);
    s_z.buf_len += take;
    p += take;
    n -= take;
    if (s_z.buf_len == OUT_BUF && !flush()) {
      return false;
    }
  }
  return true;
}

static bundle_z_status_t failed(const char *why)
{
  s_z.why = why;
  bundle_z_end();
  return BUNDLE_Z_FAILED;
}

bundle_z_status_t bundle_z_step(uint32_t out_bytes)
{
  if (!s_z.active) {
    return BUNDLE_Z_FAILED;
  }
  uint32_t goal = s_z.out + out_bytes;
  while (s_z.out < s_z.size && s_z.out < goal) {
    uint32_t want = s_z.size - s_z.out;
    SizeT room = s_z.dec.dicBufSize - s_z.dec.dicPos;
    if (want > room) {
      want = (uint32_t)room;
    }
    if (want > CALL_OUT) {
      want = CALL_OUT;
    }
    SizeT at = s_z.dec.dicPos;
    SizeT in_len = s_z.src_len - s_z.in;
    ELzmaStatus status;
    SRes res = LzmaDec_DecodeToDic(&s_z.dec, at + want, s_z.src + s_z.in, &in_len, LZMA_FINISH_ANY, &status);
    s_z.in += (uint32_t)in_len;
    uint32_t made = (uint32_t)(s_z.dec.dicPos - at);
    if (res != SZ_OK) {
      return failed("the stream is corrupt");
    }
    if (!emit(s_z.dec.dic + at, made)) {
      return failed(s_z.why);
    }
    s_z.out += made;
    if (s_z.dec.dicPos == s_z.dec.dicBufSize) {
      s_z.dec.dicPos = 0;
    }
    if (made == 0 && (in_len == 0 || status == LZMA_STATUS_FINISHED_WITH_MARK)) {
      return failed("the stream ends before the bundle does");
    }
  }
  if (s_z.out < s_z.size) {
    return BUNDLE_Z_MORE;
  }
  if (!flush()) {
    return failed(s_z.why);
  }
  bool ok = s_z.crc == s_z.expect_crc;
  bundle_z_end();
  if (!ok) {
    s_z.why = "the bundle's CRC-32 is not the header's";
    return BUNDLE_Z_FAILED;
  }
  return BUNDLE_Z_DONE;
}
