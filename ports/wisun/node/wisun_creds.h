// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* The Wi-SUN credentials a node joins with: the CA it trusts, its device
 * certificate and its private key, as NUL-terminated PEM text.
 *
 * A dev build uses the vendor SDK's demonstration chain the project's
 * generated sl_wisun_config.c carries. That chain is public: any border
 * router set up with its CA admits the node, and any device holding it is
 * admitted by such a border router. So a secure build never uses it. It is
 * built with the owner's own chain, from the folder NODESCALE_WISUN_CREDENTIALS
 * names (ca.pem, device.pem, device.key), which cmake/secure_profile.cmake
 * compiles into the image through tools/wisun_credentials.py; a secure build
 * without that folder, or given the demonstration chain, fails.
 */

#ifndef WISUN_CREDS_H
#define WISUN_CREDS_H

#include <stdint.h>

#if defined(NODESCALE_SECURE_BUILD)
extern const uint8_t wisun_owner_ca_certificate[];
extern const uint8_t wisun_owner_device_certificate[];
extern const uint8_t wisun_owner_device_private_key[];
#define WISUN_CREDS_CA           wisun_owner_ca_certificate
#define WISUN_CREDS_DEVICE_CERT  wisun_owner_device_certificate
#define WISUN_CREDS_DEVICE_KEY   wisun_owner_device_private_key
#else
#include "sl_wisun_config.h"
#define WISUN_CREDS_CA           wisun_config_ca_certificate
#define WISUN_CREDS_DEVICE_CERT  wisun_config_device_certificate
#define WISUN_CREDS_DEVICE_KEY   wisun_config_device_private_key
#endif

#endif /* WISUN_CREDS_H */
