// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Starts the AppMain task, which runs the NodeScale runtime's event loop
// (firmware/runtime/app.c), and says what it does first. wp2_fg25_app's
// app_init.c on the dev kit: the console on the WSTK's VCOM rather than USB,
// the kit's two LEDs, and no coprocessor link, because there is no MG24.

#include "sl_main_init.h"
#include "cmsis_os2.h"
#include "app.h"
#include "app_log.h"
#include "ble_core.h"
#include "port_core.h"
#include "cli.h"
#include "console.h"
#include "dm_core.h"
#include "features.h"
#include "led_mgr.h"
#include "net_core.h"
#include "ota_mgr.h"
#include "fault.h"
#include "reset.h"
#include "sl_simple_led_instances.h"
#include "supervisor.h"
#include "sys_core.h"
#include "uart_console.h"
#include "vm.h"

// LED0 (PC06) and LED1 (PC07) on the radio board, owned by led_mgr.
const sl_led_t *const led_mgr_leds[LED_MGR_COUNT] = {
  [LED_MGR_GREEN] = &sl_led_led0,
  [LED_MGR_RED]   = &sl_led_led1,
};

// MCU watchdog: 65537 cycles of the ULFRCO (~1 kHz), about 65 s, as on WP2.
#define WDOG_PERIOD_SEL wdogPeriod_64k
#define WDOG_FEED_PERIOD_MS 1000

// The console's iostream instance: EUSART0 TX PA08 / RX PA09, 115200 baud.
#define CONSOLE_UART_NAME   "vcom"
#define CONSOLE_POLL_MS     5

#define APP_STACK_SIZE_BYTES  (8192UL)

void app_init(void)
{
  app_main_start(APP_STACK_SIZE_BYTES);
}

static void wdog_feed(void *arg)
{
  (void)arg;
  reset_wdog_feed();
}

void app_start(void)
{
  // The VCOM carries the log. Unlike USB it needs no host to be attached.
  sl_iostream_t *console = uart_console_init(CONSOLE_UART_NAME);
  const console_vm_hooks_t vm_hooks = { vm_wake, vm_interrupt };
  console_init(console, uart_console_rx_start, &vm_hooks);
  sl_iostream_set_system_default(console_out_stream());
  app_log_iostream_set(console_log_stream());

  app_log_info("--- FG25 dev kit (BRD4270B) ---\n");
  led_mgr_init();

  fault_report();
  reset_log_cause();

  // The data model, with its NV values, before the VM: an application's
  // registration finds its compiled-in sets and the feature mask in place.
  dm_core_init(net_core_sets() | FEATURE_APP_ENABLED);
  fault_publish();

  // The configured network and the gateway protocol on it, before the VM:
  // the network never waits on Python.
  net_core_init();
  ble_core_init();
  port_core_init();
  ota_mgr_init();
  sys_core_init();
  cli_init();
  supervisor_init();
  app_set_loop_poll(cli_poll, CONSOLE_POLL_MS);

  // Armed last: the loop is about to start draining the queue, which is the
  // precondition for the feed ever running.
  if (reset_wdog_start(WDOG_PERIOD_SEL) == SL_STATUS_OK) {
    register_periodic_event(wdog_feed, WDOG_FEED_PERIOD_MS);
  } else {
    app_log_level(APP_LOG_LEVEL_ERROR, "ERROR: watchdog NOT armed\n");
  }
}
