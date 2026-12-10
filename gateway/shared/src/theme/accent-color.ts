// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useMantineTheme } from '@mantine/core'

/**
 * The colour a shared control draws in when it is not the primary action:
 * a link to a device, the filter button and its count, a ready Identify.
 *
 * A console names it as `theme.other.accentColor`, a key of its theme's
 * `colors`. Without one it is Mantine's `blue`, which these controls drew
 * before the key existed, so a console that sets nothing looks as it did.
 */
export const DEFAULT_ACCENT_COLOR = 'blue'

/** The accent colour key the current theme names, or Mantine's `blue`. */
export function useAccentColor(): string {
  const accent = useMantineTheme().other?.accentColor
  return accent ? accent : DEFAULT_ACCENT_COLOR
}
