// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* LED Manager Module
 *
 * Sole owner of the image's GREEN and RED indicator LEDs. Every module that
 * wants to show status on these LEDs expresses its intent through this API; no
 * one else drives them directly. The image names its LEDs in led_mgr_leds[]:
 * a board may have both; the reference node's main SoC and coprocessor each
 * have only a green one. Without a RED LED its state is still kept (led_mgr_get() reads
 * it back) but drives nothing.
 *
 * The manager layers a low-priority "heartbeat" on top of whatever steady state
 * callers have set: a brief wink of the GREEN LED once per second, dispatched
 * from the AppMain event loop. If the loop wedges, the wink stops and the LED
 * freezes -- an at-a-glance sign that the system loop is no longer running.
 * The wink's timing is a pattern an image may change (led_mgr_set_pattern());
 * every pattern blinks from the loop, so each one keeps that property.
 * Higher-priority annunciators (e.g. identify mode) gate the heartbeat off while
 * they own the LEDs via led_mgr_set_heartbeat().
 */

#ifndef LED_MGR_H
#define LED_MGR_H

#include <stdbool.h>
#include <stdint.h>
#include "sl_led.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    LED_MGR_GREEN,
    LED_MGR_RED,
    LED_MGR_COUNT
} led_mgr_id_t;

/**
 * @brief Defined by the image: its LED for each id, NULL where the board has
 *        none. GREEN carries the heartbeat and must be present.
 * @note A link-time table, not an init argument, so led_mgr_set() works before
 *       led_mgr_init() (the main SoC lights RED at the very start of its boot).
 */
extern const sl_led_t *const led_mgr_leds[LED_MGR_COUNT];

/**
 * @brief Start the heartbeat tick.
 * @note Call once from app_start() before any module that sets LED state.
 */
void led_mgr_init(void);

/**
 * @brief Set the steady (base) state of an LED and apply it to hardware.
 * @param id  Which LED.
 * @param on  true = on, false = off.
 * @note Safe to call from any task context: it performs two independent
 *       word-atomic writes (base state + GPIO) and reads no heartbeat state.
 */
void led_mgr_set(led_mgr_id_t id, bool on);

/**
 * @brief Read the steady (base) state of an LED.
 * @param id  Which LED.
 * @return The base state last set via led_mgr_set() (ignores transient winks).
 */
bool led_mgr_get(led_mgr_id_t id);

/**
 * @brief Enable or disable the heartbeat wink.
 * @param enable  true to wink GREEN once per second, false to hold base state.
 * @note AppMain context only. Used by higher-priority annunciators (identify)
 *       to take over the LEDs without the heartbeat interfering.
 */
void led_mgr_set_heartbeat(bool enable);

/** The heartbeat wink: GREEN inverted for 100 ms of every second. */
#define LED_MGR_HEARTBEAT_ON_MS   100
#define LED_MGR_HEARTBEAT_OFF_MS  900

/**
 * @brief Set the heartbeat's timing: GREEN inverted for @p on_ms, then at its
 *        base state for @p off_ms, repeating.
 * @note AppMain context only. Each is clamped to 50 ms .. 10 s, so a pattern
 *       always blinks and a frozen LED still means a stopped loop. Takes effect
 *       at the next phase.
 */
void led_mgr_set_pattern(uint16_t on_ms, uint16_t off_ms);

/**
 * @brief The heartbeat's timing as last set, so an annunciator that takes the
 *        LED over (identify) can put it back.
 */
void led_mgr_get_pattern(uint16_t *on_ms, uint16_t *off_ms);

#ifdef __cplusplus
}
#endif

#endif // LED_MGR_H
