// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/* Custom bootloader communications interface for UART-RPC protocol
 *
 * RPC commands handled (sent by host):
 *   dfu_init(slot)              -> ret(slot, status)
 *   dfu_chunk(slot, offset, data) -> ret(slot, status)
 *   dfu_check(slot)             -> ret(slot, status)
 *   reboot(slot, msDelay)       -> ret(slot, status)
 *   get(slot)                   -> ret(slot, ver, btn, led)
 */

//#include "communication/btl_communication.h"
#include "core/btl_bootload.h"
#include "core/btl_reset.h"
#include "api/btl_interface.h"
// app_base/ moves the application to 64 KiB (readme.md, "Memory Configuration"),
// and every source of this bootloader must see the same address.
_Static_assert(BTL_APPLICATION_BASE == FLASH_BASE + 0x00010000UL,
               "app_base/ is not ahead of the SDK on the include path");

#if defined(BOOTLOADER_NONSECURE)
  #include "parser/gbl/btl_gbl_parser_ns.h"
#else
  #include "parser/gbl/btl_gbl_parser.h"
#endif
#include "core/btl_util.h"
#include "driver/btl_serial_driver.h"
#include "driver/btl_driver_delay.h"
#include "sl_memory_manager.h"
#include "em_cmu.h"
#include "em_timer.h"

#include "uart_rpc/uart_rpc.h"
#include "uart_rpc/uart_hal.h"
#include "qcbor/qcbor.h"
#include "qcbor/qcbor_spiffy_decode.h"

#include <string.h>

// -----------------------------------------------------------------------------
// Configuration

// Bootloader version, negative so the host tells it from the application.
// It runs at 921600 on the crystal and takes chunks of up to 1024 bytes,
// polled without pause; coproc_dfu.c speaks to -102 or later only.
#define BOOTLOADER_VER  -102

// Idle timeout: exit communication_main() if no RPC activity (seconds)
#define RPC_IDLE_TIMEOUT_S  5

// The WP2 MG24's crystal tuning, as wp2_mg24_app configures it
// (sl_clock_manager_oscillator_config.h); BSP_CLK_HFXO_FREQ is its frequency.
#define HFXO_CTUNE          140

// -----------------------------------------------------------------------------
// Static state

static uart_rpc_context_t *s_rpc_context;

// Parser state
static ParserContext_t   s_parserContext;
static DecryptContext_t  s_decryptContext;
static AuthContext_t     s_authContext;

// Shared image properties and callbacks (set by communication_main)
static ImageProperties_t *s_imageProps;
static const BootloaderParserCallbacks_t *s_parseCb;

// Session control flags (set by RPC handler, read by polling loop)
static volatile bool s_session_done;
static volatile bool s_reboot_requested;
static volatile int32_t s_session_status;

// Idle timeout tracking: a command arrived in this pass of the loop (rpc_handler)
static volatile bool s_active;

// -----------------------------------------------------------------------------
// Forward declarations

static void rpc_handler(const char *command, QCBORDecodeContext *args_decoder);
static void send_ret_int(int64_t slot, int64_t status);
static void send_ret_get(int64_t slot);

// -----------------------------------------------------------------------------
// Functions

// SYSCLK from the 40 MHz crystal, as the application clocks its end of the
// link: USART0 runs from PCLK, and the reset's free-running 19 MHz HFRCO gives
// 921600 baud only 0.6 % off before its own tolerance; 40 MHz gives 919540,
// -0.22 %, the application's own figure. Every session ends in a reset, which
// puts the clocks back.
static void clock_from_hfxo(void)
{
  CMU_HFXOInit_TypeDef hfxo = CMU_HFXOINIT_DEFAULT;
  int ctune_xo = HFXO_CTUNE + CMU_HFXOCTuneDeltaGet();
  int ctune_max = (int)(_HFXO_XTALCTRL_CTUNEXOANA_MASK >> _HFXO_XTALCTRL_CTUNEXOANA_SHIFT);
  hfxo.ctuneXiAna = HFXO_CTUNE;
  hfxo.ctuneXoAna = (uint8_t)(ctune_xo < 0 ? 0 : (ctune_xo > ctune_max ? ctune_max : ctune_xo));
  CMU_HFXOInit(&hfxo);
  SystemHFXOClockSet(BSP_CLK_HFXO_FREQ);
  CMU_ClockSelectSet(cmuClock_SYSCLK, cmuSelect_HFXO);
}

void communication_init(void)
{
  sl_memory_init();
  clock_from_hfxo();
  uart_init();
}

// Milliseconds since the session started, from TIMER0 (delay_init() runs it
// at SYSCLK / 1024): its 16 bits wrap every 1.7 s, so the loop below reads it
// on every pass and keeps the sum.
static uint32_t s_ticks;
static uint16_t s_last_cnt;

static uint32_t session_ms(void)
{
  uint16_t cnt = (uint16_t)TIMER0->CNT;
  s_ticks += (uint16_t)(cnt - s_last_cnt);
  s_last_cnt = cnt;
  return (uint32_t)(((uint64_t)s_ticks * 1024U * 1000U) / BSP_CLK_HFXO_FREQ);
}

// The receiver's clock (uart_hal.h), for its stale-frame timeout: the
// session's, which the loop below reads often enough to keep.
uint32_t uart_hal_ms(void)
{
  return session_ms();
}

int32_t communication_start(void)
{
  uart_hal_handle_t handle = uart_hal_init(NULL, 0);
  s_rpc_context = uart_rpc_init(handle, rpc_handler);
  if (s_rpc_context == NULL) {
    return BOOTLOADER_ERROR_COMMUNICATION_INIT;
  }
  return BOOTLOADER_OK;
}

int32_t communication_main(void)
{
  ImageProperties_t imageProps = {
    .contents = 0U,
    .instructions = 0U,
    .imageCompleted = false,
    .imageVerified = false,
    .bootloaderVersion = 0,
    .application = { 0 },
#if defined(SEMAILBOX_PRESENT) || defined(CRYPTOACC_PRESENT)
    .seUpgradeVersion = 0
#endif
  };

  const BootloaderParserCallbacks_t parseCb = {
    .context = NULL,
    .applicationCallback = bootload_applicationCallback,
    .metadataCallback = NULL,
    .bootloaderCallback = bootload_bootloaderCallback
  };

  // Expose to RPC handler
  s_imageProps = &imageProps;
  s_parseCb = &parseCb;
  s_session_done = false;
  s_reboot_requested = false;
  s_session_status = BOOTLOADER_OK;

  delay_init();
  s_last_cnt = (uint16_t)TIMER0->CNT;
  s_ticks = 0;
  uint32_t last_ms = 0;

  // Read the UART without pause. At 921600 a 10 ms nap is 1150 bytes, more
  // than half the receive ring: the LDMA would stop at the half not handed
  // back and USART0 would overrun. The host sends nothing until a frame's
  // reply, so the frame's handling (the parser, a flash write) costs nothing.
  while (!s_session_done) {
    s_active = false;
    uart_rpc_rx_poll(s_rpc_context);
    uint32_t now = session_ms();
    if (s_active) {
      last_ms = now;
    } else if (now - last_ms >= (uint32_t)RPC_IDLE_TIMEOUT_S * 1000U) {
      // Allow app to boot if timeout (return BOOTLOADER_OK)
      break;
    }
  }

  // Post-loop: handle reboot if requested
  if (s_reboot_requested) {
    if (imageProps.imageCompleted && imageProps.imageVerified) {
      // Commit bootloader upgrade if applicable
      if ((imageProps.contents & BTL_IMAGE_CONTENT_BOOTLOADER)
          && (imageProps.bootloaderVersion > bootload_getBootloaderVersion())) {
#if defined(BOOTLOADER_NONSECURE)
        bootload_commitBootloaderUpgrade(imageProps.bootloaderUpgradeSize);
#else
        bootload_commitBootloaderUpgrade(BTL_UPGRADE_LOCATION,
                                         imageProps.bootloaderUpgradeSize);
#endif
      }
      reset_resetWithReason(BOOTLOADER_RESET_REASON_GO);
    } else {
      reset_resetWithReason(BOOTLOADER_RESET_REASON_BADIMAGE);
    }
  }

  return s_session_status;
}

void communication_shutdown(void)
{
  // Nothing to clean up
}

// -----------------------------------------------------------------------------
// RPC handler

static void rpc_handler(const char *command, QCBORDecodeContext *args_decoder)
{
  s_active = true;

  if (strcmp(command, "dfu_init") == 0) {
    // dfu_init(slot)
    int64_t args[1];
    size_t n = 0;
    uart_rpc_decode_int_args(args_decoder, args, 1, &n);
    int64_t slot = (n >= 1) ? args[0] : 0;

    // Initialize parser
    memset(s_imageProps, 0, sizeof(ImageProperties_t));
#if defined(BOOTLOADER_NONSECURE)
    parser_init(PARSER_FLAG_PARSE_CUSTOM_TAGS);
#elif defined(_SILICON_LABS_32B_SERIES_3)
    // Series 3 needs secondary auth context
    static AuthContext_t s_authContext2;
    parser_init(&s_parserContext, &s_decryptContext,
                &s_authContext, &s_authContext2,
                PARSER_FLAG_PARSE_CUSTOM_TAGS);
    s_imageProps->instructions = 0xFFFFFFFFFFFFFFFFU;
#else
    parser_init(&s_parserContext, &s_decryptContext,
                &s_authContext, PARSER_FLAG_PARSE_CUSTOM_TAGS);
    s_imageProps->instructions = 0xFFU;
#endif
    s_imageProps->imageCompleted = false;
    s_imageProps->imageVerified = false;

    send_ret_int(slot, 1);

  } else if (strcmp(command, "dfu_chunk") == 0) {
    // dfu_chunk(slot, offset, data)
    // Args: [slot(int), offset(int), data(bstr)]
    QCBORItem item;

    QCBORDecode_EnterArray(args_decoder, &item);

    int64_t slot = 0;
    QCBORDecode_GetInt64(args_decoder, &slot);

    int64_t offset = 0;
    QCBORDecode_GetInt64(args_decoder, &offset);
    (void)offset;  // Offset is implicit in sequential GBL parsing

    UsefulBufC data_buf;
    QCBORDecode_GetByteString(args_decoder, &data_buf);

    QCBORDecode_ExitArray(args_decoder);

    if (QCBORDecode_GetError(args_decoder) != QCBOR_SUCCESS
        || data_buf.ptr == NULL || data_buf.len == 0) {
      send_ret_int(slot, 0);
      return;
    }

    // Feed data to parser
#if defined(BOOTLOADER_NONSECURE)
    int32_t ret = parser_parse((uint8_t *)data_buf.ptr, data_buf.len,
                               s_imageProps);
#else
    int32_t ret = parser_parse(&s_parserContext, s_imageProps,
                               (uint8_t *)data_buf.ptr, data_buf.len,
                               s_parseCb);
#endif

    send_ret_int(slot, (ret == BOOTLOADER_OK) ? 1 : 0);

  } else if (strcmp(command, "dfu_check") == 0) {
    // dfu_check(slot)
    int64_t args[1];
    size_t n = 0;
    uart_rpc_decode_int_args(args_decoder, args, 1, &n);
    int64_t slot = (n >= 1) ? args[0] : 0;

    bool ok = s_imageProps->imageCompleted && s_imageProps->imageVerified;
    send_ret_int(slot, ok ? 1 : 0);

  } else if (strcmp(command, "reboot") == 0) {
    // reboot(slot, msDelay)
    int64_t args[2];
    size_t n = 0;
    uart_rpc_decode_int_args(args_decoder, args, 2, &n);
    int64_t slot = (n >= 1) ? args[0] : 0;

    send_ret_int(slot, 1);

    // Allow UART shift register to drain before resetting
    int64_t ms = (n >= 2) ? args[1] : 0;
    if (ms > 0) {
      delay_milliseconds((uint32_t)ms, true);
    }

    // Signal main loop to exit and reboot
    s_reboot_requested = true;
    s_session_done = true;

  } else if (strcmp(command, "get") == 0) {
    // get(slot) -> ret(slot, ver, btn, led)
    int64_t args[1];
    size_t n = 0;
    uart_rpc_decode_int_args(args_decoder, args, 1, &n);
    int64_t slot = (n >= 1) ? args[0] : 0;

    send_ret_get(slot);
  }
}

// -----------------------------------------------------------------------------
// Response helpers

static void send_ret_int(int64_t slot, int64_t status)
{
  int64_t args[] = { slot, status };
  uart_rpc_send_command_int_args(s_rpc_context, "ret", args, 2);
}

static void send_ret_get(int64_t slot)
{
  // In bootloader context: report bootloader version, no button, no LED
  int64_t args[] = { slot, (int64_t)BOOTLOADER_VER, 0, 0 };
  uart_rpc_send_command_int_args(s_rpc_context, "ret", args, 4);
}
