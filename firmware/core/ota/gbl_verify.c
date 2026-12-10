// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Checking a signed GBL a step at a time (gbl_verify.h). */

#include "gbl_verify.h"

#include <string.h>

#include "crc32.h"

#define TAG_HEADER    0x03A617EBu
#define TAG_SIGNATURE 0xF70A0AF7u
#define TAG_END       0xFC0404FCu

#define GBL_MAJOR_MASK    0xFF000000u
#define GBL_MAJOR_VERSION 0x03000000u
#define GBL_TYPE_ENCRYPTED 0x00000001u
#define GBL_TYPE_SIGNED    0x00000100u

#define TAG_HEAD_LEN 8u   // id, then length, both little-endian words
#define END_LEN      (TAG_HEAD_LEN + 4u)
#define SIG_LEN      (TAG_HEAD_LEN + CRYPTO_P256_SIG_LEN)

enum {
  P_TAG,     // read the tag header at tag_at
  P_HASH,    // hash and CRC up to tag_at
  P_SIG,     // read the signature tag
  P_END,     // read the end tag and check the CRC
  P_PAD,     // check the padding
  P_VERIFY,  // the ECDSA verify
  P_DONE,
};

static uint32_t le32(const uint8_t *p)
{
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static gbl_verify_result_t finish(gbl_verify_t *v, gbl_verify_result_t result, const char *reason)
{
  v->phase = P_DONE;
  v->result = (uint8_t)result;
  v->reason = reason;
  return result;
}

static bool read_at(gbl_verify_t *v, uint32_t offset, uint8_t *buf, uint32_t len)
{
  if (len > v->most_read) {
    v->most_read = len;
  }
  return v->read(v->read_ctx, offset, buf, len);
}

void gbl_verify_init(gbl_verify_t *v, uint32_t size, const uint8_t *pubkey, gbl_verify_read_fn read,
                     void *read_ctx)
{
  memset(v, 0, sizeof *v);
  v->size = size;
  v->pubkey = pubkey;
  v->read = read;
  v->read_ctx = read_ctx;
  v->phase = P_TAG;
  v->result = GBL_VERIFY_CONTINUE;
  sha256_init(&v->sha);
}

// One tag header, at tag_at. The first must be the header tag, read with its
// value (version, type) in the same step.
static gbl_verify_result_t step_tag(gbl_verify_t *v, uint8_t *buf)
{
  uint32_t at = v->tag_at;
  bool first = at == 0;
  uint32_t want = first ? TAG_HEAD_LEN + 8u : TAG_HEAD_LEN;

  if (v->size < want || at > v->size - want) {
    return finish(v, GBL_VERIFY_E_TRUNCATED, "the file ends before the end tag");
  }
  if (!read_at(v, at, buf, want)) {
    return finish(v, GBL_VERIFY_E_READ, "the slot could not be read");
  }
  uint32_t id = le32(buf);
  uint32_t len = le32(buf + 4);
  if (len > v->size - at - TAG_HEAD_LEN) {
    return finish(v, GBL_VERIFY_E_TRUNCATED, "a tag runs past the end of the file");
  }

  if (first) {
    if (id != TAG_HEADER || len != 8u) {
      return finish(v, GBL_VERIFY_E_FORMAT, "it does not start with a GBL header tag");
    }
    if ((le32(buf + 8) & GBL_MAJOR_MASK) != GBL_MAJOR_VERSION) {
      return finish(v, GBL_VERIFY_E_FORMAT, "not GBL format version 3");
    }
    v->gbl_type = le32(buf + 12);
    if (v->gbl_type & GBL_TYPE_ENCRYPTED) {
      return finish(v, GBL_VERIFY_E_FORMAT, "an encrypted GBL");
    }
  } else if (id == TAG_HEADER) {
    return finish(v, GBL_VERIFY_E_FORMAT, "a second header tag");
  } else if (id == TAG_SIGNATURE) {
    if (len != CRYPTO_P256_SIG_LEN) {
      return finish(v, GBL_VERIFY_E_FORMAT, "a signature tag that is not 64 bytes");
    }
    // Everything before this tag is signed and already hashed.
    v->sig_at = at;
    v->phase = P_SIG;
    return GBL_VERIFY_CONTINUE;
  } else if (id == TAG_END) {
    return finish(v, GBL_VERIFY_E_UNSIGNED, "no signature tag");
  }

  v->tag_at = at + TAG_HEAD_LEN + len;
  v->phase = P_HASH;
  return GBL_VERIFY_CONTINUE;
}

// Bring the hash and the CRC up to tag_at, one read at a time.
static gbl_verify_result_t step_hash(gbl_verify_t *v, uint8_t *buf)
{
  uint32_t n = v->tag_at - v->hashed;
  if (n == 0) {
    v->phase = P_TAG;
    return GBL_VERIFY_CONTINUE;
  }
  if (n > GBL_VERIFY_STEP_LEN) {
    n = GBL_VERIFY_STEP_LEN;
  }
  if (!read_at(v, v->hashed, buf, n)) {
    return finish(v, GBL_VERIFY_E_READ, "the slot could not be read");
  }
  sha256_update(&v->sha, buf, n);
  v->crc = crc32_update(v->crc, buf, n);
  v->hashed += n;
  if (v->hashed == v->tag_at) {
    v->phase = P_TAG;
  }
  return GBL_VERIFY_CONTINUE;
}

gbl_verify_result_t gbl_verify_step(gbl_verify_t *v, uint8_t *buf)
{
  if (v->phase == P_DONE) {
    return (gbl_verify_result_t)v->result;
  }
  v->steps++;

  switch (v->phase) {
    case P_TAG:
      return step_tag(v, buf);

    case P_HASH:
      return step_hash(v, buf);

    case P_SIG:
      // The signature tag: its header and r, s. The hash stops before it; the
      // CRC runs on through the end tag's header. step_tag found it fits.
      if (!read_at(v, v->sig_at, buf, SIG_LEN)) {
        return finish(v, GBL_VERIFY_E_READ, "the slot could not be read");
      }
      memcpy(v->sig, buf + TAG_HEAD_LEN, CRYPTO_P256_SIG_LEN);
      v->crc = crc32_update(v->crc, buf, SIG_LEN);
      sha256_final(&v->sha, v->digest);
      v->end_at = v->sig_at + SIG_LEN;
      v->phase = P_END;
      return GBL_VERIFY_CONTINUE;

    case P_END:
      if (v->size - v->end_at < END_LEN) {
        return finish(v, GBL_VERIFY_E_TRUNCATED, "the file ends before the end tag");
      }
      if (!read_at(v, v->end_at, buf, END_LEN)) {
        return finish(v, GBL_VERIFY_E_READ, "the slot could not be read");
      }
      if (le32(buf) != TAG_END) {
        return finish(v, GBL_VERIFY_E_FORMAT, "the signature tag is not the last tag before the end tag");
      }
      if (le32(buf + 4) != 4u) {
        return finish(v, GBL_VERIFY_E_FORMAT, "an end tag that does not hold a 4-byte CRC");
      }
      v->crc = crc32_update(v->crc, buf, TAG_HEAD_LEN);
      if (le32(buf + TAG_HEAD_LEN) != v->crc) {
        return finish(v, GBL_VERIFY_E_CRC, "the end tag's CRC does not match");
      }
      v->pad_at = v->end_at + END_LEN;
      v->phase = P_PAD;
      return GBL_VERIFY_CONTINUE;

    case P_PAD: {
      uint32_t n = v->size - v->pad_at;
      if (n == 0) {
        v->phase = P_VERIFY;
        return GBL_VERIFY_CONTINUE;
      }
      if (n > GBL_VERIFY_STEP_LEN) {
        n = GBL_VERIFY_STEP_LEN;
      }
      if (!read_at(v, v->pad_at, buf, n)) {
        return finish(v, GBL_VERIFY_E_READ, "the slot could not be read");
      }
      for (uint32_t i = 0; i < n; i++) {
        if (buf[i] != 0xFFu) {
          return finish(v, GBL_VERIFY_E_PADDING, "bytes after the end tag that are not 0xFF padding");
        }
      }
      v->pad_at += n;
      return GBL_VERIFY_CONTINUE;
    }

    case P_VERIFY: {
      // The one ECDSA verify, alone in its step: it reads nothing.
      uint32_t before = v->most_read;
      v->most_read = 0;
      gbl_verify_result_t r;
      if (!(v->gbl_type & GBL_TYPE_SIGNED)) {
        r = finish(v, GBL_VERIFY_E_UNSIGNED, "the header does not say signed");
      } else if (!crypto_p256_verify(v->pubkey, v->digest, v->sig)) {
        r = finish(v, GBL_VERIFY_E_SIGNATURE, "the signature does not verify with the key");
      } else {
        r = finish(v, GBL_VERIFY_OK, NULL);
      }
      v->verify_step_read = v->most_read;
      if (before > v->most_read) {
        v->most_read = before;
      }
      return r;
    }

    default:
      return finish(v, GBL_VERIFY_E_FORMAT, "the check lost its place");
  }
}

const char *gbl_verify_result_name(gbl_verify_result_t result)
{
  switch (result) {
    case GBL_VERIFY_CONTINUE:    return "continue";
    case GBL_VERIFY_OK:          return "ok";
    case GBL_VERIFY_E_READ:      return "read";
    case GBL_VERIFY_E_FORMAT:    return "format";
    case GBL_VERIFY_E_TRUNCATED: return "truncated";
    case GBL_VERIFY_E_UNSIGNED:  return "unsigned";
    case GBL_VERIFY_E_CRC:       return "crc";
    case GBL_VERIFY_E_PADDING:   return "padding";
    case GBL_VERIFY_E_SIGNATURE: return "signature";
  }
  return "?";
}
