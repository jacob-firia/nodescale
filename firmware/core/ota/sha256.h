// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* sha256 — SHA-256 (FIPS 180-4), portable, for the bundle's hash.
 *
 * In core, so the bundle check runs the same on every device and in the host
 * tests, with no crypto library underneath. Incremental: the check feeds the
 * slot to it a slice at a time.
 */

#ifndef SHA256_H
#define SHA256_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SHA256_LEN 32

typedef struct {
  uint32_t state[8];
  uint64_t bytes;
  uint8_t block[64];
  size_t fill;
} sha256_ctx_t;

void sha256_init(sha256_ctx_t *ctx);
void sha256_update(sha256_ctx_t *ctx, const void *data, size_t len);
void sha256_final(sha256_ctx_t *ctx, uint8_t out[SHA256_LEN]);

#ifdef __cplusplus
}
#endif

#endif /* SHA256_H */
