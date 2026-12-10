// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Starts the AppMain task, which runs the NodeScale runtime's event loop
// (firmware/runtime/app.c), and says what it does first: the USB console and
// its CLI, the LED heartbeat, the coprocessor link to the MG24, the data model, the
// network, BLE, firmware updates, the MicroPython VM and its supervisor, and
// the watchdog.
#include <stdio.h>
#include <string.h>

#include "sl_main_init.h"
#include "cmsis_os2.h"
#include "app.h"
#include "app_log.h"
#include "core_port.h"
#include "ble_core.h"
#include "port_core.h"
#include "cli.h"
#include "console.h"
#include "dm_core.h"
#include "fault.h"
#include "features.h"
#include "coproc_link_client.h"
#include "fw_trial_port.h"
#include "led_mgr.h"
#include "log_ring.h"
#include "coproc_core.h"
#include "coproc_dfu.h"
#include "modnodescale.h"
#include "net_core.h"
#include "ota_mgr.h"
#include "reset.h"
#include "safe_out.h"
#include "site_key.h"
#include "sl_simple_led_instances.h"
#include "supervisor.h"
#include "sys_core.h"
#include "uart_hal.h"
#include "usb_dfu.h"
#include "usb_drv.h"
#if WP2_HAT_CONSOLE
#include "hat_console.h"
#include "uart_console.h"
#endif
#include "vm.h"

// The board's one indicator LED ("D1" on the board), owned by led_mgr; WP2 has no red one.
const sl_led_t *const led_mgr_leds[LED_MGR_COUNT] = {
  [LED_MGR_GREEN] = &sl_led_led,
  [LED_MGR_RED]   = NULL,
};

// MCU watchdog: 65537 cycles of the ULFRCO (~1 kHz), about 65 s: the WDOG0CLK branch is
// the ULFRCO in this image's sl_clock_manager_tree_config.h.
#define WDOG_PERIOD_SEL wdogPeriod_64k
#define WDOG_FEED_PERIOD_MS 1000

// The coprocessor link to the MG24 (core/coproc_link): XG_UART, EUSART1 TX PA06 / RX PA07,
// no flow control.
#define LINK_UART_NAME      "XG_UART"
#define LINK_POLL_MS        5

#define APP_STACK_SIZE_BYTES  (8192UL)

static sl_iostream_t *s_console;

// The tokenized log's ring (core/log_ring.h): kept across a reset, so a
// crash's last records reach the gateway after it.
#define LOG_RING_BYTES (LOG_RING_HEADER_SIZE + 2048)
static uint32_t s_log_ring[LOG_RING_BYTES / sizeof(uint32_t)] __attribute__((section(".noinit")));

void app_init(void)
{
  // First: an output an application declared safe goes to its safe state
  // before any task runs (safe_out.h).
  safe_out_boot();
  app_main_start(APP_STACK_SIZE_BYTES);
}

// Feeding from a periodic event proves the sleeptimer, the RTOS timer
// service, the event queue and dispatch are all alive.
static void wdog_feed(void *arg)
{
  (void)arg;
  reset_wdog_feed();
}

static void loop_poll(void)
{
  coproc_link_client_poll();
  coproc_dfu_poll();
  usb_dfu_poll();
  cli_poll();
}

void app_start(void)
{
  bool log_kept = log_ring_init(s_log_ring, sizeof s_log_ring, core_random32());

  const console_vm_hooks_t vm_hooks = { vm_wake, vm_interrupt };
#if WP2_HAT_CONSOLE
  // The hat build: the console is the Pi UART (hat_console.h). USB stays up,
  // unused by the console.
  (void)usb_cdc_iostream_init();
  s_console = uart_console_init_stream(hat_console_init());
  console_init(s_console, uart_console_rx_start, &vm_hooks);
  sl_iostream_set_system_default(console_out_stream());
#else
  // The USB CDC console carries the log. Wait up to 2 s for a terminal so the
  // boot lines are not lost; writes with none attached are dropped.
  s_console = usb_cdc_iostream_init();
  console_init(s_console, usb_cdc_rx_start, &vm_hooks);
  sl_iostream_set_system_default(console_out_stream());
  await_usb_cdc_connection(8);
#endif
  app_log_iostream_set(console_log_stream());

  app_log_info("--- WP2 FG25 bring-up ---\n");
  // Bring-up smoke test: led_mgr's heartbeat winks the LED once a second from
  // the AppMain loop, so a steady wink proves the clocks, the RTOS, its timer
  // service and the loop are all running.
  led_mgr_init();

  fault_report();
  reset_log_cause();
  // Each boot leaves a record, so the gateway sees a reset in the log's order.
  char cause[RESET_REASON_LEN];
  reset_cause_str(cause, sizeof cause);
  log_ring_put(APP_LOG_LEVEL_INFO, LOG_SRC_CORE, "boot: %s, log %s\n", cause,
               log_kept ? "kept" : "new");
  fw_trial_port_init();  // before anything a bad core could hang in: counts its boot

  // The coprocessor link first: the network and BLE replay into its sessions. An
  // MG24 update borrows its UART.
  uart_hal_handle_t link_uart = uart_hal_init(LINK_UART_NAME, COPROC_LINK_BAUD);
  coproc_link_client_init(link_uart);
  coproc_dfu_init(link_uart);
  coproc_core_init();

  // The data model, with its NV values, before the VM: an application's
  // registration finds its compiled-in sets and the feature mask in place.
  dm_core_init(net_core_sets() | FEATURE_APP_ENABLED);
  fault_publish();
  modnodescale_nv_boot();

  // The configured network and the gateway protocol on it, before the VM:
  // the network never waits on Python.
  net_core_init();
  ble_core_init();
  port_core_init();
  ota_mgr_init();

  // The console's input feeds the CLI, or the Python REPL once handed over.
  usb_dfu_init(usb_cdc_is_connected);
  sys_core_init();
  cli_init();
  site_key_init();
  safe_out_init();
  supervisor_init();
  app_set_loop_poll(loop_poll, LINK_POLL_MS);

  // Armed last: the loop is about to start draining the queue, which is the
  // precondition for the feed ever running.
  if (reset_wdog_start(WDOG_PERIOD_SEL) == SL_STATUS_OK) {
    register_periodic_event(wdog_feed, WDOG_FEED_PERIOD_MS);
  } else {
    core_log(APP_LOG_LEVEL_ERROR, "ERROR: watchdog NOT armed\n");
  }
}
