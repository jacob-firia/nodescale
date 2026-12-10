// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* app_port.h — between the runtime's loop (app.c) and the build that hosts it
 * (app_rtos.c or app_bare.c). Private to runtime/; images use app.h.
 *
 * The build owns the queue, the wait and the timers; app.c owns what a pass
 * of the loop does with an event and the statistics it keeps. */

#ifndef APP_PORT_H
#define APP_PORT_H

#include <stdint.h>
#include "app.h"

/** One pass of the loop, after the wait: run @p e (NULL when the wait found
 *  nothing), then the image's poll, and keep the statistics. @p queue_count
 *  is the queue's depth before the wait. */
void app_loop_pass(const AppEvent_t *e, uint32_t queue_count);

/** The queue was full and @p count events were lost: count them, and log
 *  the first of a burst. It logs, so app_bare.c, whose posts come from
 *  interrupts, tallies drops there and reports them from AppMain. */
void app_loop_dropped(uint32_t count);

/** The image set (period_ms > 0) or cleared (0) its loop poll: the build
 *  bounds its wait for an event to @p period_ms. */
void app_port_set_poll_period(uint32_t period_ms);

#endif /* APP_PORT_H */
