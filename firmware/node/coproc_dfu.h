// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* coproc_dfu — the coprocessor's firmware update, fed from the image staged in the
 * main SoC's slot (TheoryOfOps.md 6.2).
 *
 * The main SoC asks the coprocessor application to reboot into its serial bootloader
 * (`bootloader` on the coprocessor link), takes the UART from the link client and
 * speaks the bootloader's protocol (wp2_mg24_boot_app/boot_comm_rpc.c):
 * get, dfu_init, dfu_chunk, dfu_check, reboot. It probes with `get` at the
 * link's rate, 921600, and sends chunks of 1024 bytes: the bootloader must be
 * version -102 or later. One that answers with an older version is refused
 * (COPROC_DFU_REFUSED, the staged image kept); one that runs at another rate never
 * answers (COPROC_DFU_NO_LINK). Changing the bootloader is an SWD flash. Then the
 * link client takes the UART back and says hello to the new image.
 *
 * The rules:
 * a dfu_chunk is never resent, since the bootloader ignores the offset and
 * writes each chunk where the last one ended; an attempt that loses a reply
 * ends, and the next starts over from dfu_init. The bootloader keeps control
 * of an application it could not complete, so a coprocessor left in its bootloader
 * is found by the next attempt's probe. On Thread the coprocessor is the node's
 * radio: the node is off the network for the attempt, about 13 s.
 * AppMain only.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "uart_rpc/uart_hal.h"

typedef enum {
  COPROC_DFU_OK,          /* the coprocessor accepted the image and rebooted into it */
  COPROC_DFU_NO_LINK,     /* the bootloader never answered */
  COPROC_DFU_TIMEOUT,     /* a reply was lost mid-attempt */
  COPROC_DFU_REFUSED,     /* the bootloader is too old, refused a chunk, or failed dfu_check */
  COPROC_DFU_SLOT,        /* the staged image could not be read */
} coproc_dfu_result_t;

typedef void (*coproc_dfu_done_fn)(coproc_dfu_result_t result);

/** The link's UART, which the DFU borrows at the link's rate. An image with
 *  no coprocessor never calls it, and coproc_dfu_start() then refuses. */
void coproc_dfu_init(uart_hal_handle_t uart);

/**
 * Start feeding the staged coprocessor image (fw_slot_owner.h) to the coprocessor. The slot
 * is leased until it ends. @p done is called once, on AppMain.
 * @return false if no coprocessor image is staged, one is already running, or the
 *         slot is busy.
 */
bool coproc_dfu_start(coproc_dfu_done_fn done);

bool coproc_dfu_active(void);

/** Read the bootloader's replies. From the loop poll, every few ms. */
void coproc_dfu_poll(void);

typedef struct {
  bool active;
  const char *step;       /* where the attempt is, or where the last one ended */
  uint32_t sent;          /* image bytes the bootloader accepted */
  uint32_t size;
  uint32_t elapsed_ms;    /* the attempt so far, or the last attempt's */
  uint32_t attempts;      /* since boot */
  coproc_dfu_result_t last;   /* the last attempt's outcome */
} coproc_dfu_status_t;
void coproc_dfu_get_status(coproc_dfu_status_t *out);

const char *coproc_dfu_result_name(coproc_dfu_result_t result);
