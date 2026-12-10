// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { consoleNav, type ConsoleConfig } from '@iot/web-platform/console'

import { demoBrand } from './brand'

/**
 * The reference console: its brand and the console's own rail. There
 * are no pack sections: the reference console is the proof that the platform
 * runs with no pack installed, so a pack route here would be a boundary leak.
 */
export const demoConsole: ConsoleConfig = {
  brand: demoBrand,
  tagline: 'IoT Operations Platform',
  nav: consoleNav,
}
