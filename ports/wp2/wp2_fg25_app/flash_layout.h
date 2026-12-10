// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/*
 * The FG25's internal flash, bottom to top (TheoryOfOps.md 6.1): the
 * bootloader, the core, LittleFS, the image slot, NVM3. The slot's place is
 * the bootloader's (wp2_fg25_boot_app, btl_storage_slot_cfg.h) and NVM3's is
 * NVM3_BASE (CMakeLists.txt); neither moves short of a bootloader update. The
 * application's image and its rollback copy live at the slot's top
 * (app_area.h), downloads below them. The edge that moves is the one between
 * the core and LittleFS, and a core update moves it: memory_flash_size in the
 * .slcp, the autogen linker file and LAYOUT_FS_BASE together.
 *
 * A change that moves the slot or NVM3 is a new layout: it takes a new number
 * in the image's product ID (config/app_properties_config.h), so neither
 * layout's core accepts the other's image over the air. This is layout 2.
 */
#ifndef LAYOUT_FLASH_H
#define LAYOUT_FLASH_H

#define LAYOUT_PAGE_SIZE   (8192u)
#define LAYOUT_TOP         (0x08000000u + 1920u * 1024u)

#define LAYOUT_CORE_BASE   (0x08006000u)
#define LAYOUT_FS_BASE     (0x080E0000u)   // the core's end (872 KB)
#define LAYOUT_SLOT_BASE   (0x08136000u)
#define LAYOUT_SLOT_SIZE   (640u * 1024u)
#define LAYOUT_NVM3_BASE   (0x081D6000u)
#define LAYOUT_NVM3_SIZE   (40u * 1024u)

#define LAYOUT_FS_SIZE     (LAYOUT_SLOT_BASE - LAYOUT_FS_BASE)

#endif
