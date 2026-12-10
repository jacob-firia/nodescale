// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// USB CDC ACM console: an sl_iostream for output, and a receive task for input.

#include "sl_usbd_core.h"
#include "sl_usbd_class_cdc_acm.h"
#include "sl_usbd_class_cdc_acm_instances.h"
#include "sl_iostream.h"
#include "cmsis_os2.h"
#include "em_device.h"
#include "em_system_generic.h"
#include "app_log.h"
#include "core_port.h"
#include "log_ring.h"
#include "usb_drv.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

// Default ensures the device still enumerates if usb_serial_init() is skipped.
char usb_serial_str[USB_SERIAL_STR_LEN] = "0000000000000000";

void usb_serial_init(void)
{
  uint64_t uid = SYSTEM_GetUnique();
  snprintf(usb_serial_str, sizeof(usb_serial_str),
           "%08lX%08lX",
           (unsigned long)(uid >> 32),
           (unsigned long)(uid & 0xFFFFFFFFu));
}

#define WR_BUFFER_SIZE           (512)

// One bulk packet. The receive task hands each packet to the sink before it
// re-arms the endpoint, so the sink's backpressure paces the host.
#define RX_CHUNK                 (64)

// The read MUST block with no timeout (TheoryOfOps.md 8.4 rule 1). On a
// timeout the SDK aborts the OUT endpoint by setting SNAK and flushing its FIFO,
// but leaves the transfer armed on the caller's buffer and the endpoint semaphore
// as it was, so the next packet lands in s_rx_buf while the previous one is still
// being copied out: one 64-byte window of the stream silently replaced by the
// following packet. Blocking forever is safe: a bus reset, a detach or the
// interface going idle aborts the transfer through the SDK's endpoint-abort path,
// which releases the semaphore, and the read returns an error.
#define RX_READ_BLOCKING         (0)

// Pause before re-arming when there is no host, or after a read failed. Some of
// those failures return at once, and an unpaced retry would spin.
#define RX_IDLE_MS               (100)

#define RX_TASK_STACK_BYTES      (1024)

static sl_iostream_t s_stream;
static __ALIGNED(4) uint8_t s_txbuf[WR_BUFFER_SIZE];
static osMutexId_t s_tx_lock;
static uint16_t s_write_timeout = 100; // ms: keeps a stalled host from blocking the writer

// A host that holds the port open (DTR) without reading it: every write would
// wait out its timeout, several per log line, and stall whichever task logs
// (AppMain's loop poll can take tens of seconds). So the first write that
// times out marks the console stalled, and from then on writes are dropped
// without waiting. One asynchronous write, the note below, stays queued on
// the IN endpoint; its completion is the sign the host reads again, and the
// next write first says how much was dropped. A terminal that closes the port
// and opens it again (DTR) starts afresh.
static volatile bool s_stalled;
static volatile bool s_probe_busy;   // the note is queued on the endpoint
static volatile bool s_was_connected;
static uint32_t s_dropped;           // bytes dropped while stalled, under s_tx_lock
static __ALIGNED(4) uint8_t s_probe[] = "\r\n(console: output dropped until this terminal reads)\r\n";

static usb_cdc_rx_sink_t s_rx_sink;
static __ALIGNED(4) uint8_t s_rx_buf[RX_CHUNK];
static uint64_t s_rx_task_stack[RX_TASK_STACK_BYTES / sizeof(uint64_t)];

static sl_status_t usb_cdc_iostream_write_async(void *context, sli_iostream_write_async_op_t *async_op)
{
  (void)context;
  (void)async_op;

  // Not implemented
  return SL_STATUS_NOT_AVAILABLE;
}

// A terminal is attached when the class is enabled *and* the host asserts DTR.
// Writes drop silently without it.
bool usb_cdc_is_connected(void)
{
  bool enabled = false;
  if (sl_usbd_cdc_acm_is_enabled(sl_usbd_cdc_acm_cdc_acm_number, &enabled) != SL_STATUS_OK
      || !enabled) {
    return false;
  }

  uint8_t line_state = 0;
  if (sl_usbd_cdc_acm_get_line_control_state(sl_usbd_cdc_acm_cdc_acm_number,
                                             &line_state) != SL_STATUS_OK) {
    return false;
  }
  return (line_state & SL_USBD_CDC_ACM_CTRL_DTR) != 0;
}

// The note's transfer ended: sent, so the host reads again; or aborted (a bus
// reset, a detach), so the next stalled write queues it again.
static void probe_done(uint8_t class_nbr, void *p_buf, uint32_t buf_len, uint32_t xfer_len, void *arg,
                       sl_status_t status)
{
  (void)class_nbr;
  (void)p_buf;
  (void)buf_len;
  (void)arg;
  if (status == SL_STATUS_OK && xfer_len > 0) {
    s_stalled = false;
  }
  s_probe_busy = false;
}

// Under s_tx_lock: the console is stalled, so drop @p n bytes, and queue the
// note if it is not queued already.
static void drop_stalled(size_t n)
{
  s_dropped += n;
  if (!s_probe_busy) {
    s_probe_busy = true;
    if (sl_usbd_cdc_acm_write_async(sl_usbd_cdc_acm_cdc_acm_number, s_probe, sizeof s_probe - 1u, probe_done,
                                    NULL) != SL_STATUS_OK) {
      s_probe_busy = false;
    }
  }
}

static sl_status_t write_chunks(const uint8_t *src, size_t buffer_length);

// Any task may write: the log from AppMain and Python's output from the VM task.
// The lock keeps their transfers whole and the bounce buffer single-owner.
static sl_status_t usb_cdc_iostream_write(void *context, const void *buffer, size_t buffer_length)
{
  (void)context;
  bool connected = usb_cdc_is_connected();
  if (connected && !s_was_connected) {
    s_stalled = false;   // a terminal (re)opened the port
  }
  s_was_connected = connected;
  if (!connected) {
    return SL_STATUS_OK;
  }

  (void)osMutexAcquire(s_tx_lock, osWaitForever);
  sl_status_t status = SL_STATUS_OK;
  if (s_stalled) {
    drop_stalled(buffer_length);
  } else {
    if (s_dropped > 0) {
      char note[64];
      int n = snprintf(note, sizeof note, "\r\n(console: %lu bytes of output dropped)\r\n", (unsigned long)s_dropped);
      s_dropped = 0;
      status = write_chunks((const uint8_t *)note, (size_t)n);
    }
    if (status == SL_STATUS_OK) {
      status = write_chunks(buffer, buffer_length);
    }
  }
  (void)osMutexRelease(s_tx_lock);
  return status;
}

// Under s_tx_lock. A write that times out marks the console stalled and drops
// what is left.
static sl_status_t write_chunks(const uint8_t *src, size_t buffer_length)
{
  sl_status_t status = SL_STATUS_OK;
  while (buffer_length > 0) {
    uint32_t chunk = buffer_length > WR_BUFFER_SIZE ? WR_BUFFER_SIZE : buffer_length;
    uint32_t xfer_len = 0u;
    memcpy(s_txbuf, src, chunk);   // the USB DMA needs an aligned source
    status = sl_usbd_cdc_acm_write(sl_usbd_cdc_acm_cdc_acm_number, s_txbuf, chunk,
                                   s_write_timeout, &xfer_len);
    if (status == SL_STATUS_TIMEOUT) {
      s_stalled = true;
      drop_stalled(buffer_length - xfer_len);
      break;
    }
    if (status != SL_STATUS_OK || xfer_len == 0) {
      break;
    }
    src += xfer_len;
    buffer_length -= xfer_len;
  }
  return status;
}

// Input goes through the receive task only; nothing reads the stream directly.
static sl_status_t usb_cdc_iostream_read(void *context, void *buffer, size_t buffer_length, size_t *bytes_read)
{
  (void)context;
  (void)buffer;
  (void)buffer_length;
  *bytes_read = 0;
  return SL_STATUS_NOT_SUPPORTED;
}

static void enum_watch_start(void);

sl_iostream_t *usb_cdc_iostream_init(void)
{
  s_tx_lock = osMutexNew(NULL);
  assert(s_tx_lock != NULL);
  enum_watch_start();
  s_stream.context = NULL;
  s_stream.write = usb_cdc_iostream_write;
  s_stream.write_async = usb_cdc_iostream_write_async;
  s_stream.read = usb_cdc_iostream_read;
  return &s_stream;
}

static void rx_task(void *arg)
{
  (void)arg;
  for (;;) {
    bool enabled = false;
    if (sl_usbd_cdc_acm_is_enabled(sl_usbd_cdc_acm_cdc_acm_number, &enabled) != SL_STATUS_OK
        || !enabled) {
      osDelay(RX_IDLE_MS);
      continue;
    }
    uint32_t xfer = 0;
    sl_status_t status = sl_usbd_cdc_acm_read(sl_usbd_cdc_acm_cdc_acm_number, s_rx_buf,
                                              sizeof(s_rx_buf), RX_READ_BLOCKING, &xfer);
    // An aborted read still reports what it transferred; pass those bytes on.
    if (xfer > 0) {
      s_rx_sink(s_rx_buf, xfer);
    }
    if (status != SL_STATUS_OK) {
      osDelay(RX_IDLE_MS);
    }
  }
}

void usb_cdc_rx_start(usb_cdc_rx_sink_t sink, osPriority_t priority)
{
  s_rx_sink = sink;
  const osThreadAttr_t attr = {
    .name       = "usb_rx",
    .stack_mem  = s_rx_task_stack,
    .stack_size = sizeof(s_rx_task_stack),
    .priority   = priority,
  };
  osThreadId_t id = osThreadNew(rx_task, NULL, &attr);
  assert(id != NULL);
  (void)id;
}

void await_usb_cdc_connection(int retries)
{
  while (retries > 0) {
    if (usb_cdc_is_connected()) {
      break;
    }

    retries--;
    if (retries > 0) {
      osDelay(250);
    }
  }
}

void usb_cdc_set_write_timeout(uint16_t timeout_ms)
{
  s_write_timeout = timeout_ms;
}

// ---------------------------------------------------------------------------
// The enumeration watch.
//
// Some hosts trigger this: the device answers the host's first
// GET_DESCRIPTOR, then drops its D+ pull-up across the host's second bus
// reset. The core is left running, SDIS clear, suspended, with no SOF; nothing
// in the stack notices, since the device is "attached" as far as it knows, and
// the host has given up on a port with nothing on it. Every host sets the
// address within milliseconds of a reset, so a reset not followed by an address
// is a stalled enumeration whatever caused it. The watch then takes the device
// off the bus, powers the USB module down and starts it as at boot: the host
// sees a new connect and enumerates again.
//
// A device with no host (no cable, or docked on a Pi with none) sees no bus
// reset, so the watch never acts on it. Each reconnect waits for a new reset
// before it can act again, so a host that will not enumerate is not retried in
// a loop.

#define ENUM_WATCH_POLL_MS       (50)
#define ENUM_ADDRESS_TIMEOUT_MS  (1500)   // after the last bus reset
#define RECONNECT_OFF_MS         (200)    // off the bus: the hub sees a disconnect
#define ENUM_WATCH_STACK_BYTES   (1024)
#define ENUM_TRACE_LEN           (16)

// The bus events the stack reports, kept for the log line that follows a
// reconnect (what the device saw before it stalled).
typedef struct {
  uint32_t ms;
  uint8_t  event;   // sl_usbd_bus_event_t, or ENUM_EV_* below
} enum_trace_t;

enum { ENUM_EV_ADDRESSED = 0x10, ENUM_EV_RECONNECT = 0x11 };

static enum_trace_t s_trace[ENUM_TRACE_LEN];
static volatile uint8_t s_trace_n;          // entries written, saturates at the length
static volatile uint32_t s_last_reset_ms;
static volatile bool s_reset_pending;       // a bus reset with no address since
static uint32_t s_reconnects;
static uint64_t s_watch_stack[ENUM_WATCH_STACK_BYTES / sizeof(uint64_t)];

// The registers that say what the core thought, read when it stalled.
static struct {
  uint32_t dsts, gintsts, dctl, pcgcctl, ctrl, status;
  uint8_t state;
} s_stall;
static bool s_stall_unreported;

static uint32_t now_ms(void)
{
  return (uint32_t)core_uptime_ms();
}

static void trace(uint8_t event)
{
  uint32_t cs = core_crit_enter();
  if (s_trace_n < ENUM_TRACE_LEN) {
    s_trace[s_trace_n].ms = now_ms();
    s_trace[s_trace_n].event = event;
    s_trace_n++;
  }
  core_crit_exit(cs);
}

// The stack calls this from its core task (a weak hook nothing else defines).
void sl_usbd_on_bus_event(sl_usbd_bus_event_t event)
{
  trace((uint8_t)event);
  if (event == SL_USBD_EVENT_BUS_RESET) {
    s_last_reset_ms = now_ms();
    s_reset_pending = true;
  }
}

// The SDK driver's own initialiser (sli_usbd_driver.h, not on the include path):
// the core reset and register set-up it runs once at boot.
sl_status_t sli_usbd_driver_init(void);

static void reconnect(void)
{
  // Off the bus: SDIS set, the core soft-reset and clamped.
  (void)sl_usbd_core_stop_device();
#if defined(USB_APBS)
  // The module off as well, so the PHY starts as it does at power-up.
  USB_APBS->EN_CLR = USB_EN_EN;
  for (uint32_t i = 0; i < 100000u && (USB_APBS->EN & USB_EN_DISABLING); i++) {
  }
#endif
  osDelay(RECONNECT_OFF_MS);
  (void)sli_usbd_driver_init();
  (void)sl_usbd_core_start_device();
}

static void snapshot_stall(sl_usbd_device_state_t state)
{
  s_stall.state = (uint8_t)state;
#if defined(USBAHB_AHBS) && defined(USB_APBS)
  s_stall.dsts = USBAHB_AHBS->DSTS;
  s_stall.gintsts = USBAHB_AHBS->GINTSTS;
  s_stall.dctl = USBAHB_AHBS->DCTL;
  s_stall.pcgcctl = USBAHB_AHBS->PCGCCTL;
  s_stall.ctrl = USB_APBS->CTRL;
  s_stall.status = USB_APBS->STATUS;
#endif
}

// Once a terminal is attached again: how many times the watch reconnected, and
// what the device saw and held the first time it stalled. Runs in the
// application task: the formatting and the log's own record need more stack
// than the watch has.
static void report_stall(void *arg)
{
  (void)arg;
  char line[160];
  int n = 0;
  uint8_t count = s_trace_n;
  for (uint8_t i = 0; i < count && n < (int)sizeof line - 16; i++) {
    n += snprintf(line + n, sizeof line - (size_t)n, " %lu:%u", (unsigned long)s_trace[i].ms,
                  (unsigned)s_trace[i].event);
  }
  core_log(APP_LOG_LEVEL_WARNING,
           "usb: enumeration stalled, reconnected %lu time(s); first: state %u dsts 0x%08lx gintsts 0x%08lx "
           "dctl 0x%08lx pcgcctl 0x%08lx ctrl 0x%08lx status 0x%08lx\n",
           (unsigned long)s_reconnects, (unsigned)s_stall.state, (unsigned long)s_stall.dsts,
           (unsigned long)s_stall.gintsts, (unsigned long)s_stall.dctl, (unsigned long)s_stall.pcgcctl,
           (unsigned long)s_stall.ctrl, (unsigned long)s_stall.status);
  core_log(APP_LOG_LEVEL_WARNING, "usb: bus events (ms:event; 2 reset, 3 suspend, 4 resume, 16 address, 17 reconnect):%s\n",
           line);
}

static void enum_watch_task(void *arg)
{
  (void)arg;
  bool addressed_traced = false;
  for (;;) {
    osDelay(ENUM_WATCH_POLL_MS);

    sl_usbd_device_state_t state = SL_USBD_DEVICE_STATE_NONE;
    (void)sl_usbd_core_get_device_state(&state);
    if (state == SL_USBD_DEVICE_STATE_ADDRESSED || state == SL_USBD_DEVICE_STATE_CONFIGURED) {
      s_reset_pending = false;
      if (!addressed_traced) {
        trace(ENUM_EV_ADDRESSED);
        addressed_traced = true;
      }
    }

    if (s_reset_pending && now_ms() - s_last_reset_ms >= ENUM_ADDRESS_TIMEOUT_MS) {
      s_reset_pending = false;
      if (s_reconnects == 0) {
        snapshot_stall(state);
        s_stall_unreported = true;
      }
      s_reconnects++;
      trace(ENUM_EV_RECONNECT);
      addressed_traced = false;
      reconnect();
    }

    if (s_stall_unreported && usb_cdc_is_connected() && core_post(report_stall, NULL)) {
      s_stall_unreported = false;
    }
  }
}

static void enum_watch_start(void)
{
  const osThreadAttr_t attr = {
    .name       = "usb_watch",
    .stack_mem  = s_watch_stack,
    .stack_size = sizeof(s_watch_stack),
    // Above the tasks that run the node, so a busy boot cannot hold it off.
    .priority   = osPriorityAboveNormal,
  };
  osThreadId_t id = osThreadNew(enum_watch_task, NULL, &attr);
  assert(id != NULL);
  (void)id;
}
