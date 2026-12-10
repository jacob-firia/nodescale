// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The hat build's console UART, set up as the generated code sets up an
// iostream_eusart instance (autogen/sl_iostream_init_eusart_instances.c), by
// hand: the standalone image's .slcp has no instance on EUSART0.

#include "hat_console.h"
#include "sl_iostream_eusart.h"
#include "sl_iostream_uart.h"
#include "sl_clock_manager.h"
#include "sl_device_peripheral.h"
#include "sl_hal_gpio.h"
#include "em_device.h"
#include "em_assert.h"

// 115200 8N1, no flow control: the Pi opens its UART without RTS/CTS for this
// build (the RCP's 460800 with RTS/CTS is the RCP's alone). PA10/PA11 stay off.
#define HAT_BAUD        115200
#define HAT_RX_BUF      512

static sl_iostream_uart_t s_uart;
static sl_iostream_eusart_context_t s_ctx;
static uint8_t s_rx_buf[HAT_RX_BUF];
static sli_iostream_uart_periph_t s_periph = {
  .rx_irq_number = EUSART0_RX_IRQn,
#if defined(SL_CATALOG_POWER_MANAGER_PRESENT)
  .tx_irq_number = EUSART0_TX_IRQn,
#endif
};

sl_iostream_t *hat_console_init(void)
{
  sl_iostream_eusart_config_t config = {
    .eusart = SL_PERIPHERAL_EUSART0,
    .eusart_nbr = 0,
    .bus_clock = SL_BUS_CLOCK_EUSART0,
    .baudrate = HAT_BAUD,
    .parity = SL_IOSTREAM_EUSART_UART_NO_PARITY,
    .flow_control = SL_IOSTREAM_EUSART_UART_FLOW_CTRL_NONE,
    .stop_bits = SL_IOSTREAM_EUSART_UART_STOP_BITS_1,
    .port_index = 0,
    .tx_port = SL_GPIO_PORT_A,
    .tx_pin = 8,
    .rx_port = SL_GPIO_PORT_A,
    .rx_pin = 9,
  };
  sl_iostream_uart_config_t uart_config = {
    .rx_dma_cfg = { .src = (uint8_t *)&EUSART0->RXDATA,
                    .xfer_cfg = SL_HAL_LDMA_TRANSFER_CFG_PERIPHERAL(*SL_DMA_SIGNAL_EUSART0_RXFL) },
    .tx_dma_cfg = { .dst = (uint8_t *)&EUSART0->TXDATA,
                    .xfer_cfg = SL_HAL_LDMA_TRANSFER_CFG_PERIPHERAL(*SL_DMA_SIGNAL_EUSART0_TXFL) },
    .rx_buffer = s_rx_buf,
    .rx_buffer_length = sizeof s_rx_buf,
    .enable_high_frequency = true,   // EUSART0CLK is EM01GRPCCLK
    .lf_to_crlf = false,
    .rx_when_sleeping = true,
    .sw_flow_control = false,
    .async_tx_enabled = false,
    .uart_periph = &s_periph,
  };
  sl_status_t status = sl_iostream_eusart_init(&s_uart, &uart_config, &config, &s_ctx);
  EFM_ASSERT(status == SL_STATUS_OK);
  (void)status;
  return &s_uart.stream;
}

void EUSART0_TX_IRQHandler(void)
{
  sl_iostream_eusart_irq_handler(&s_uart);
}

void EUSART0_RX_IRQHandler(void)
{
  sl_iostream_eusart_irq_handler(&s_uart);
}
