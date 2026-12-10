// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import {
  Alert,
  Badge,
  Button,
  Skeleton,
  ThemeIcon,
  createTheme,
  mergeThemeOverrides,
  rem,
  type MantineThemeOverride,
} from '@mantine/core'
import { brandBlue, tungstenDark } from './brand-colors'
import type { BrandConfig } from './brand-config'
import { thermalExtension } from './thermal-extension'

/**
 * Shared Mantine theme factory.
 *
 * Ownership:
 * - Base palettes (brandBlue, tungstenDark)
 * - Primary color + defaultRadius
 * - Typography (Rajdhani / Inter / JetBrains Mono)
 * - Spacing + breakpoints
 * - autoContrast + focusRing
 * - Component defaults (AppShell, Card, Table, Button, NavLink, TextInput,
 *   Modal, Badge, ThemeIcon, Alert, Skeleton)
 *
 * NOT owned:
 * - The thermal palette + theme.other.thermalColors — `thermalExtension`
 *   (thermal-extension.ts), a separate override composed in by default.
 * - variantColorResolver (deliberately omitted — global variant promotions
 *   silently affect internal hover/active states of Menu.Item, Alert, etc.)
 * - per-app color-scheme body backgrounds (each app owns its index.css)
 *
 * Consumers pass an override object that is deep-merged over this base.
 *
 * Brand seam: an optional `BrandConfig` layers a product's `primaryColor` (and
 * optional `theme` override) between the shared base and the app-level
 * `override`. When omitted, the base's own defaults apply.
 *
 * Token Contract (--ct-color-*):
 * This factory consumes semantic tokens defined in `@iot/ui/tokens.css`.
 * The "ct-" prefix namespaces the design system's tokens.
 * Consuming apps MUST import `@iot/ui/tokens.css` at or above their
 * MantineProvider for themed AppShell / Card / Table / TextInput surfaces
 * to render correctly. Failing to do so yields transparent fallbacks.
 *
 * Tokens required: surface-{chassis,app,panel,input},
 * border-{chassis,panel,input}, text-heading.
 */
/** Hues with a --ct-outline-* AA ink pair in tokens.css. */
const AA_OUTLINE_COLORS = new Set(['red', 'blue', 'green', 'gray'])

export function createIotTheme(
  override: MantineThemeOverride = {},
  brand?: BrandConfig
): ReturnType<typeof createTheme> {
  const base: MantineThemeOverride = {
    autoContrast: true,
    focusRing: 'auto',
    cursorType: 'pointer',

    primaryColor: 'brand-blue',
    defaultRadius: 'sm',

    fontFamily: 'Inter, system-ui, sans-serif',
    fontFamilyMonospace: 'JetBrains Mono, monospace',
    headings: {
      fontFamily: 'Rajdhani, sans-serif',
      fontWeight: '600',
      sizes: {
        h1: { fontSize: rem(32), lineHeight: '1.2' },
        h2: { fontSize: rem(26), lineHeight: '1.3' },
        h3: { fontSize: rem(20), lineHeight: '1.4' },
      },
    },

    spacing: {
      xs: '0.5rem',
      sm: '0.75rem',
      md: '1rem',
      lg: '1.5rem',
      xl: '2rem',
    },

    breakpoints: {
      xs: '36em',
      sm: '48em',
      md: '62em',
      lg: '75em',
      xl: '88em',
    },

    colors: {
      'brand-blue': brandBlue,
      dark: tungstenDark,
      // thermal-* colors are contributed by thermalExtension (composed below).
    },

    components: {
      AppShell: {
        styles: {
          header: {
            backgroundColor: 'var(--ct-color-surface-chassis)',
            borderColor: 'var(--ct-color-border-chassis)',
          },
          navbar: {
            backgroundColor: 'var(--ct-color-surface-chassis)',
            borderColor: 'var(--ct-color-border-chassis)',
          },
          aside: {
            backgroundColor: 'var(--ct-color-surface-chassis)',
            borderColor: 'var(--ct-color-border-chassis)',
          },
          main: {
            backgroundColor: 'var(--ct-color-surface-app)',
          },
        },
      },

      Card: {
        defaultProps: { withBorder: true },
        styles: {
          root: {
            borderColor: 'var(--ct-color-border-panel)',
            backgroundColor: 'var(--ct-color-surface-panel)',
          },
        },
      },

      Table: {
        styles: {
          th: {
            fontFamily: 'Rajdhani, sans-serif',
            textTransform: 'uppercase',
            letterSpacing: '0.5px',
            color: 'var(--ct-color-text-heading)',
          },
        },
      },

      Modal: { defaultProps: { centered: true } },

      // A bordered fieldset groups fields inside a card that already has its
      // own padding; Mantine's default (spacing lg on three sides) narrowed
      // every input by twice that again, which costs a phone a quarter of its
      // field width. An unstyled fieldset keeps Mantine's zero padding.
      Fieldset: {
        styles: (_theme: unknown, props: { variant?: string }) =>
          props.variant === 'unstyled'
            ? {}
            : {
                root: {
                  paddingInline: 'var(--mantine-spacing-sm)',
                  paddingBottom: 'var(--mantine-spacing-sm)',
                },
              },
      },

      // Badge / ThemeIcon / Alert / Button — adaptive variant renders `filled`
      // in light mode and `light` in dark mode using the CSS `light-dark()`
      // function. Pure CSS, no JS, no SSR flash.
      //
      // Default to adaptive on Badge, ThemeIcon, and Alert (every instance
      // that doesn't explicitly opt out picks up the behavior). Button keeps
      // Mantine's `filled` default — adaptive is opt-in via `variant="adaptive"`
      // because most buttons should remain bold/filled in both schemes; only
      // sites that would use `variant="light"` use adaptive instead.
      //
      // Approach scoped per-component — does NOT use `variantColorResolver`,
      // which would ripple into Menu.Item / NavLink hover states.
      Badge: Badge.extend({
        defaultProps: { variant: 'adaptive' },
        vars: (theme, props) => {
          // Outline badges render their palette's shade-6 as text in light
          // mode — 2.4-3.6:1 on a white card, under the AA bar. For the hues
          // outline badges actually use, swap in the scheme-aware
          // --ct-outline-* ink (deep shade in light, Mantine's own shade-3
          // in dark), border included so the ring tracks the text. Hues
          // without a token keep Mantine's default resolution untouched.
          if (props.variant === 'outline') {
            const color = props.color ?? theme.primaryColor
            if (!AA_OUTLINE_COLORS.has(color)) {
              return { root: {} }
            }
            return {
              root: {
                '--badge-color': `var(--ct-outline-${color})`,
                '--badge-bd': `1px solid var(--ct-outline-${color})`,
              },
            }
          }
          if (props.variant !== 'adaptive') {
            return { root: {} }
          }
          const color = props.color ?? theme.primaryColor
          return {
            root: {
              '--badge-bg': `light-dark(var(--ct-adaptive-${color}-bg, var(--mantine-color-${color}-filled)), var(--mantine-color-${color}-light))`,
              '--badge-color': `light-dark(var(--ct-adaptive-${color}-fg, var(--mantine-color-${color}-contrast, var(--mantine-color-white))), var(--mantine-color-${color}-light-color))`,
              '--badge-bd': '1px solid transparent',
            },
          }
        },
      }),

      ThemeIcon: ThemeIcon.extend({
        defaultProps: { variant: 'adaptive' },
        vars: (theme, props) => {
          if (props.variant !== 'adaptive') {
            return { root: {} }
          }
          const color = props.color ?? theme.primaryColor
          return {
            root: {
              '--ti-bg': `light-dark(var(--ct-adaptive-${color}-bg, var(--mantine-color-${color}-filled)), var(--mantine-color-${color}-light))`,
              '--ti-color': `light-dark(var(--ct-adaptive-${color}-fg, var(--mantine-color-${color}-contrast, var(--mantine-color-white))), var(--mantine-color-${color}-light-color))`,
              '--ti-bd': '1px solid transparent',
            },
          }
        },
      }),

      Alert: Alert.extend({
        defaultProps: { variant: 'adaptive' },
        vars: (theme, props) => {
          if (props.variant !== 'adaptive') {
            return { root: {} }
          }
          const color = props.color ?? theme.primaryColor
          // Light mode renders a saturated banner. Per-color `--ct-alert-*`
          // tokens (tokens.css) pick a WCAG-AA (background, foreground) pair —
          // bright palettes keep `filled` + dark text, mid/deep palettes deepen
          // the background and use white text. Colors without a token fall back
          // to Mantine's `filled` + `*-contrast` (→ white) default. Dark mode is
          // unchanged: soft `*-light` tint with `*-light-color` text. The
          // message body + links pick up `--alert-color` via tokens.css.
          return {
            root: {
              '--alert-bg': `light-dark(var(--ct-alert-${color}-bg, var(--mantine-color-${color}-filled)), var(--mantine-color-${color}-light))`,
              '--alert-color': `light-dark(var(--ct-alert-${color}-fg, var(--mantine-color-${color}-contrast, var(--mantine-color-white))), var(--mantine-color-${color}-light-color))`,
              '--alert-bd': '1px solid transparent',
            },
          }
        },
      }),

      Button: Button.extend({
        // Button keeps Mantine's `filled` default. Adaptive is opt-in for sites
        // that would use `variant="light"` and want the filled-in-light /
        // light-in-dark adaptive behavior.
        styles: {
          root: {
            textTransform: 'uppercase',
            letterSpacing: '0.05em',
            fontWeight: 600,
          },
        },
        vars: (theme, props) => {
          if (props.variant !== 'adaptive') {
            return { root: {} }
          }
          const color = props.color ?? theme.primaryColor
          return {
            root: {
              '--button-bg': `light-dark(var(--ct-adaptive-${color}-bg, var(--mantine-color-${color}-filled)), var(--mantine-color-${color}-light))`,
              '--button-hover': `light-dark(var(--ct-adaptive-${color}-bg-hover, var(--mantine-color-${color}-filled-hover)), var(--mantine-color-${color}-light-hover))`,
              '--button-color': `light-dark(var(--ct-adaptive-${color}-fg, var(--mantine-color-${color}-contrast, var(--mantine-color-white))), var(--mantine-color-${color}-light-color))`,
              '--button-hover-color': `light-dark(var(--ct-adaptive-${color}-fg, var(--mantine-color-${color}-contrast, var(--mantine-color-white))), var(--mantine-color-${color}-light-color))`,
              '--button-bd': '1px solid transparent',
            },
          }
        },
      }),

      // Set as Mantine's own input variables, never as inline colours: an
      // inline colour beats Mantine's :disabled and [data-error] rules, so a
      // disabled field drew as editable and a field in error kept the plain
      // border. The border variable is left alone on a field with an error,
      // since a variable set here would still win over the error's.
      TextInput: {
        styles: (_theme: unknown, props: { error?: unknown }) => ({
          input: props.error
            ? { '--input-bg': 'var(--ct-color-surface-input)' }
            : {
                '--input-bg': 'var(--ct-color-surface-input)',
                '--input-bd': 'var(--ct-color-border-input)',
              },
        }),
      },

      // Skeleton — explicit radius default. `defaultRadius` is already 'sm', so
      // this is behaviorally a no-op today; it is the authoritative place to
      // evolve skeleton defaults (radius/animation) fleet-wide. Per-instance
      // `radius` props still override this. This is Layer 0 of the skeleton stack.
      Skeleton: Skeleton.extend({
        defaultProps: { radius: 'sm' },
      }),
    },

    other: {
      // thermalColors aliases are contributed by thermalExtension (composed below).
    },
  }
  // The thermal palette is composed as an extension rather than baked into the
  // base (thermal-extension.ts). It layers directly over the base, so the
  // thermal-* colors and theme.other.thermalColors register for every product.
  if (brand) {
    // Brand layer sits between the shared base and the app override, so a
    // product recolors the primary and can supply its own theme override while
    // app-specific tweaks (e.g. NavLink classNames) still win.
    const brandOverride = mergeThemeOverrides(
      { primaryColor: brand.primaryColor },
      brand.theme ?? {}
    )
    return createTheme(
      mergeThemeOverrides(base, thermalExtension, brandOverride, override)
    )
  }
  return createTheme(mergeThemeOverrides(base, thermalExtension, override))
}

declare module '@mantine/core' {
  export interface MantineThemeOther {
    /** The colour key shared controls draw in when they are not the primary action
     *  (`useAccentColor`); unset means Mantine's `blue`. */
    accentColor?: string
    thermalColors: {
      critical: string
      warning: string
      caution: string
      normal: string
      offline: string
    }
  }
}
