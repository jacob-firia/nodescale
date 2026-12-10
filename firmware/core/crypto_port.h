// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* crypto_port — the one public-key operation the core needs from a crypto library.
 *
 * The core hashes with its own SHA-256 (ota/sha256.h) and asks the port only to
 * check an ECDSA P-256 signature over a digest, so the same core code runs on a
 * chip's crypto engine and in the host tests:
 *
 *   - on the reference port's main SoC, PSA crypto (wp2_fg25_app/crypto_psa.c);
 *   - in the host tests, OpenSSL's libcrypto (tests/host/crypto_host.c).
 *
 * The forms are the ones the reference bootloader and the GBL format use: a
 * public key is the curve point's X then Y, 32 bytes each, big-endian; a
 * signature is r then s, 32 bytes each, big-endian.
 */

#ifndef CRYPTO_PORT_H
#define CRYPTO_PORT_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CRYPTO_P256_KEY_LEN 64
#define CRYPTO_P256_SIG_LEN 64
#define CRYPTO_DIGEST_LEN   32

/**
 * @brief Whether @p sig is a valid ECDSA P-256 signature of the SHA-256 digest
 *        @p digest by the holder of @p pubkey.
 * @return false for a bad signature, and also for a key that is not a point
 *         on the curve or any failure of the library underneath: a caller
 *         never accepts what it could not check.
 */
bool crypto_p256_verify(const uint8_t pubkey[CRYPTO_P256_KEY_LEN], const uint8_t digest[CRYPTO_DIGEST_LEN],
                        const uint8_t sig[CRYPTO_P256_SIG_LEN]);

#ifdef __cplusplus
}
#endif

#endif /* CRYPTO_PORT_H */
