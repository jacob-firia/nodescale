// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The 2.4 GHz antenna switch (antenna.h).

#include "antenna.h"

#include "antenna_config.h"
#include "sl_gpio.h"

static const sl_gpio_t s_pin = { .port = ANTENNA_SW_PORT, .pin = ANTENNA_SW_PIN };
static uint8_t s_port;

void antenna_init(void)
{
  s_port = 0;
  (void)sl_gpio_set_pin_mode(&s_pin, SL_GPIO_MODE_PUSH_PULL, ANTENNA_PORT0_LEVEL);
}

void antenna_select(uint8_t port)
{
  s_port = port ? 1 : 0;
  if ((s_port == 0) == (ANTENNA_PORT0_LEVEL != 0)) {
    (void)sl_gpio_set_pin(&s_pin);
  } else {
    (void)sl_gpio_clear_pin(&s_pin);
  }
}

uint8_t antenna_port(void)
{
  return s_port;
}
