/* SPDX-License-Identifier: Apache-2.0
 * Copyright Firia, Inc. and NodeScale contributors
 *
 * btl_secure_cfg.h: a WP2 bootloader's security settings in a secure build.
 *
 * The Gecko bootloader reads its settings from the header named by
 * BTL_CONFIG_FILE when that is defined, and from the project's generated
 * config/btl_core_cfg.h otherwise. A secure profile (cmake/secure_profile.cmake)
 * names this header, which takes every setting from btl_core_cfg.h and then
 * overrides the security ones, so the generated file stays exactly what slc
 * writes. A dev build never includes it, and its images are unchanged.
 * tools/check_secure_profile.py holds each bootloader, in each profile, to its
 * table.
 */
#ifndef BTL_SECURE_CFG_H
#define BTL_SECURE_CFG_H

#include "btl_core_cfg.h"

/* Naming BTL_CONFIG_FILE also turns off the SDK's own include of each
 * component's generated settings (storage, slots, UART, EUART, debug): the
 * named file is expected to carry them all. Include each one the project
 * generated, so a secure build reads the same settings a dev build does. */
#if __has_include("btl_storage_slot_cfg.h")
#include "btl_storage_slot_cfg.h"
#endif
#if __has_include("btl_storage_cfg.h")
#include "btl_storage_cfg.h"
#endif
#if __has_include("btl_internal_storage_cfg.h")
#include "btl_internal_storage_cfg.h"
#endif
#if __has_include("btl_spiflash_storage_cfg.h")
#include "btl_spiflash_storage_cfg.h"
#endif
#if __has_include("btl_uart_driver_cfg.h")
#include "btl_uart_driver_cfg.h"
#endif
#if __has_include("btl_euart_driver_cfg.h")
#include "btl_euart_driver_cfg.h"
#endif
#if __has_include("btl_debug_cfg.h")
#include "btl_debug_cfg.h"
#endif

#if !defined(NODESCALE_SECURE_BUILD)
#error "btl_secure_cfg.h is for a secure build profile only"
#endif

#undef BOOTLOADER_ENFORCE_SIGNED_UPGRADE
#define BOOTLOADER_ENFORCE_SIGNED_UPGRADE 1
#undef BOOTLOADER_ENFORCE_SECURE_BOOT
#define BOOTLOADER_ENFORCE_SECURE_BOOT 1
#undef BOOTLOADER_WRITE_DISABLE
#define BOOTLOADER_WRITE_DISABLE 1
/* Certificate-based secure boot stays off until production key custody is
 * settled; the profile keeps it possible. */
#undef BOOTLOADER_SUPPORT_CERTIFICATES
#define BOOTLOADER_SUPPORT_CERTIFICATES 0
#undef BOOTLOADER_FALLBACK_LEGACY_KEY
#if NODESCALE_SECURE_PROFILE == 2
/* production: trust only the key in the Secure Engine's one-time memory. */
#define BOOTLOADER_FALLBACK_LEGACY_KEY 0
#else
/* test-key: the erasable public key in the top flash page is allowed. */
#define BOOTLOADER_FALLBACK_LEGACY_KEY 1
#endif

#endif /* BTL_SECURE_CFG_H */
