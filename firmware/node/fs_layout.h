// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* fs_layout — where LittleFS lies, and what to do when a core update moved it
 * (TheoryOfOps.md 6.1, flash_layout.h).
 *
 * The file system's blocks are numbered down from the image slot: block 0
 * (with the superblock) sits just below it, and the last block faces the
 * core. So the file system's far end is the edge a core update moves, and
 * LittleFS, which only grows at its far end, can grow there in place.
 *
 * NVM3 keeps a record of the region the file system was made for. At start,
 * before the VM: a core that left more room grows the file system into it
 * (lfs2_fs_grow, keeping /apps and /data); a core that took room back, or a
 * top that moved (the slot's base), means the file system no longer fits,
 * and the VM's _boot.py formats it before mounting
 * (fs_layout_take_format_reason). A node with no record (a fresh one)
 * records the region it has.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

/** Read the record and act on it. AppMain, before vm_start(). */
void fs_layout_init(void);

/** The file system's size in blocks: the region's, unless a grow failed and
 *  it is still the size it was made. */
uint32_t fs_layout_blocks(void);

/** The flash address of block @p block. */
uint32_t fs_layout_block_addr(uint32_t block);

/** Why the file system must be formatted before it is mounted, or NULL; the
 *  first VM start after fs_layout_init() takes it, so a VM restart does not
 *  format again. */
const char *fs_layout_take_format_reason(void);

/** `fs format`: the next VM start formats the file system. The caller
 *  restarts the VM. */
void fs_layout_request_format(void);

/** Whether the file system's two superblock blocks are erased: a file system
 *  never made, which _boot.py makes without counting it a format. */
bool fs_layout_blank(void);

/** _boot.py formatted the file system, for @p why. Any task: counted in NV
 *  and app.fsFmt, logged, and reported as the application's loss, on AppMain. */
void fs_layout_formatted(const char *why);

/** Erase a block / program words within one; false on a flash error. */
bool fs_layout_erase(uint32_t block);
bool fs_layout_prog(uint32_t block, uint32_t offset, const void *data, uint32_t len);

/** Erase the page at @p addr / program words at @p addr, with the scheduler
 *  locked around the flash controller's sequence so no other task's flash
 *  write (NVM3, in AppMain) interleaves with it. False on a flash error. For
 *  LittleFS's blocks and the application's area in the slot (app_area.c). */
bool fs_layout_erase_page(uint32_t addr);
bool fs_layout_prog_words(uint32_t addr, const void *data, uint32_t len);

/** The `app` command's file-system line. */
void fs_layout_show(void);
