// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Starts the AppMain task, which runs the NodeScale runtime's event loop
// (firmware/runtime/app.c), and says what it does first: the LED heartbeat,
// the net, ble and port services, the coprocessor link's server and the watchdog.

#include "sl_main_init.h"
#include "app.h"
#include "antenna.h"
#include "app_log.h"
#include "led_mgr.h"
#include "link_server.h"
#include "reset.h"
#include "sl_iostream_rtt.h"
#include "sl_simple_led_instances.h"
#include "svc_net.h"
#include "svc_port.h"

// The board's one indicator LED ("D2" on the board), owned by led_mgr; WP2 has no red one.
const sl_led_t *const led_mgr_leds[LED_MGR_COUNT] = {
  [LED_MGR_GREEN] = &sl_led_led,
  [LED_MGR_RED]   = NULL,
};

// MCU watchdog: 262145 cycles of the 32.768 kHz LF branch, 8.0 s: WDOG0CLK is the default
// LF clock (the LFXO) in this image's sl_clock_manager_tree_config.h, and 256k is the
// longest period the hardware has.
#define WDOG_PERIOD_SEL wdogPeriod_256k
#define WDOG_FEED_PERIOD_MS 1000

// AppMain runs the link server: CBOR encoding of whole datagrams, and the
// CLI's output formatting when a command runs synchronously.
#define APP_STACK_SIZE_BYTES  (6144UL)

void app_init(void)
{
  // Before the kernel starts the radio stacks' tasks.
  antenna_init();
  app_main_start(APP_STACK_SIZE_BYTES);
}

// Feeding from a periodic event proves the sleeptimer, the RTOS timer
// service, the event queue and dispatch are all alive.
static void wdog_feed(void *arg)
{
  (void)arg;
  reset_wdog_feed();
}

void app_start(void)
{
  // The log goes to RTT. The SDK picks a UART over RTT as the default console,
  // which would be FG_UART: log text on the link corrupts every uart_rpc frame.
  sl_iostream_set_system_default(sl_iostream_rtt_handle);
  app_log_iostream_set(sl_iostream_rtt_handle);

  app_log_info("--- WP2 MG24 coprocessor ---\n");
  // The heartbeat winks the LED once a second from the AppMain loop, so a
  // steady wink proves the clocks, the RTOS, its timer service and the loop
  // are all running.
  led_mgr_init();

  reset_log_cause();

  svc_net_init();
  svc_port_init();
  link_server_init();
  app_set_loop_poll(link_server_poll, LINK_SERVER_POLL_MS);

  // Armed last: the loop is about to start draining the queue, which is the
  // precondition for the feed ever running.
  if (reset_wdog_start(WDOG_PERIOD_SEL) == SL_STATUS_OK) {
    register_periodic_event(wdog_feed, WDOG_FEED_PERIOD_MS);
  } else {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: watchdog NOT armed\n");
  }
}
