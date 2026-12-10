// SPDX-License-Identifier: Apache-2.0
// Copyright Firia, Inc. and NodeScale contributors
//
// gpio_enterBootloader() for the WP2 RCP bootloaders, in place of the SDK's.
// The project gives this header to the SDK's
// bootloader/platform/bootloader/gpio/gpio-activation/btl_gpio_activation_s2.c
// alone, included first (sdk_source_include in its CMakeLists.txt).
//
// The WP2 HAT's boot line is driven by the Raspberry Pi and held low by a 10 kΩ
// pull-down on the board; the Pi drives it high to ask for the bootloader
// (ports/wp2/WP2Hardware.md, section 7). The SDK's function is written for
// a button: it drives the pin as an output to charge a decoupling capacitor, then
// reads it with an internal pull, and so fights the Pi whenever it asks. Ours
// only reads the pin as a plain input.
//
// Our function is defined here; the SDK's definition, which follows in its
// file, is renamed so the two do not collide, and the linker drops it, since
// nothing calls it. That depends on the stock file's text, so the project pins
// its SHA-256 beside this hook (sdk_pin).
#ifndef BTL_GPIO_INPUT_H
#define BTL_GPIO_INPUT_H

#include "config/btl_config.h"
#include "em_device.h"
#include "em_gpio.h"
#include "btl_gpio_activation.h"
#include "btl_gpio_activation_cfg.h"

#if !defined(_CMU_CLKEN0_MASK)
#error "btl_gpio_input.h is written for Series 2 parts, whose GPIO clock is in CMU_CLKEN0"
#endif

bool gpio_enterBootloader(void)
{
  CMU->CLKEN0_SET = CMU_CLKEN0_GPIO;
  GPIO_PinModeSet(SL_BTL_BUTTON_PORT, SL_BTL_BUTTON_PIN, gpioModeInput, 0);
  // Give the input synchronizer time to settle before the pin is read.
  for (int i = 0; i < 100; i++) {
  }
  bool requested = GPIO_PinInGet(SL_BTL_BUTTON_PORT, SL_BTL_BUTTON_PIN) != 0;
  GPIO_PinModeSet(SL_BTL_BUTTON_PORT, SL_BTL_BUTTON_PIN, gpioModeDisabled, 0);
  return requested;
}

#define gpio_enterBootloader btl_gpio_activation_sdk_unused

#endif
