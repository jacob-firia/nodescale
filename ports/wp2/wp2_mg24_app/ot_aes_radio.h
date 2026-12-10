// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* ot_aes_radio: OpenThread's AES blocks on RADIOAES, for keys PSA lets out (ot_aes_radio.c). */
#ifndef OT_AES_RADIO_H
#define OT_AES_RADIO_H

#include <stdbool.h>
#include <stdint.h>

#include <openthread/error.h>
#include <openthread/platform/crypto.h>

// One AES-ECB block for OpenThread: RADIOAES when enabled and the key is
// exportable, else the platform's own (the Secure Engine). The image's wrap
// of otPlatCryptoAesEncrypt (ot_aes_radio.c) calls it.
otError ot_aes_radio_encrypt(otCryptoContext *aContext, const uint8_t *aInput, uint8_t *aOutput);

// On from boot; off sends every block to the Secure Engine.
void ot_aes_radio_enable(bool on);
bool ot_aes_radio_enabled(void);
void ot_aes_radio_counts(uint32_t *fast, uint32_t *slow, unsigned *keys_usable, unsigned *keys_not);
void ot_aes_radio_clear_counts(void);

#endif
