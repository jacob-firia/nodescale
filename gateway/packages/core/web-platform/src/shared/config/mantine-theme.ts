// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { createIotTheme } from '@iot/ui/theme'
import navlinkOverrides from '../ui/navlink-overrides.module.css'

/**
 * The gateway console's Mantine theme
 *
 * Thin wrapper over the shared @iot/ui/theme factory. All palettes, typography,
 * spacing, component defaults, and theme.other shape are owned by
 * `createIotTheme()`. Semantic surface/border/text tokens resolve via
 * `@iot/ui/tokens.css` (imported at the providers layer).
 *
 * The one override: NavLink classNames wire the console's own
 * navlink-overrides CSS module. The factory deliberately omits NavLink because
 * each app wires its own sidebar styling.
 */
export const gatewayMantineTheme = createIotTheme({
  components: {
    NavLink: {
      classNames: {
        root: navlinkOverrides.root,
        label: navlinkOverrides.label,
      },
    },
  },
})
