// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* usb_dfu — updating the node over its USB console (FirmwareUpdate.md §7).
 *
 * `dfu` at the console hands the port to a binary session that fills the
 * slot with an FG25 image, an MG24 image or an application bundle, then runs
 * the same check, commit, MG24 DFU or install as a mesh download would. The
 * wire is the `dfu fg` session with an optional target in fg_init (absent,
 * an FG25 image), so a host that sends no target is still understood:
 *
 *     COBS( CBOR(["cmd", [slot, args...]]) + CRC16-CCITT big-endian ) + 0x00
 *
 * answered by ["ret", [slot, status, ...]], status 0 for success. The ops are
 * fg_get, fg_init(size, version[, target]), fg_chunk(offset, bytes),
 * fg_verify and fg_commit(version). Nothing is destructive before
 * fg_commit: until then the node runs what it ran.
 *
 * The session holds the slot (fw_slot_hold()) from its start to its end, so
 * no download or multicast image takes it meanwhile, and ends on one of five
 * exits: DTR dropped, 30 s idle, the 10-minute cap, four empty frames, or
 * done (after a commit). AppMain only.
 */
#pragma once

#include <stdbool.h>

/** Register `dfu`. @p connected says whether a terminal holds the port (DTR),
 *  or NULL where the console has no such signal. */
void usb_dfu_init(bool (*connected)(void));

/** The session's input, exits and replies. From the AppMain loop poll. */
void usb_dfu_poll(void);
