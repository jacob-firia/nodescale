// SPDX-License-Identifier: Apache-2.0
// Copyright Firia, Inc. and NodeScale contributors
//
// The WP2 MG24's application starts 64 KiB into flash, not at the SDK's 24 KiB:
// this bootloader, with its RPC link to the FG25, is larger than 24 KiB
// (readme.md, "Memory Configuration"). The SDK sets the address in its
// api/btl_interface.h and offers no setting, so the project puts this folder
// ahead of the SDK's on its include path (CMakeLists.txt). A source names the
// SDK's header as api/btl_interface.h or as btl_interface.h; this folder has
// both, and each reads the SDK's header, then moves the address. Neither has an
// include guard, so the address is set again whenever one is included. The SDK's
// own api/*.c find its header beside them first, and keep the stock address;
// none of them uses it. boot_comm_rpc.c asserts the result.
#include_next "api/btl_interface.h"

#undef BTL_APPLICATION_BASE
#define BTL_APPLICATION_BASE (FLASH_BASE + 0x00010000UL)
