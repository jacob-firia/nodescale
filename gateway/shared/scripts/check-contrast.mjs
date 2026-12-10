#!/usr/bin/env node
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { hex } from 'wcag-contrast'

// ── Alarm text pairs — WCAG AA (4.5:1). Mirrors tokens.css alarm-* pairs. ──
const TEXT_PAIRS = [
  { name: 'alarm-critical', bg: '#DC2626', fg: '#ffffff' },
  { name: 'alarm-warning',  bg: '#F59E0B', fg: '#000000' },
  { name: 'alarm-caution',  bg: '#FBBF24', fg: '#000000' },
  { name: 'alarm-normal',   bg: '#10B981', fg: '#000000' },
  { name: 'alarm-offline',  bg: '#6B7280', fg: '#ffffff' },
]
const TEXT_THRESHOLD = 4.5

// ── Relative-performance verdict palette (--ct-color-perf-*) — WCAG AA (4.5:1).
// Rendered as PerformanceBadge outline-label text on the card surface, so each
// token is measured as fg vs the card surface (#ffffff light / #1F1F1F dark).
// Solid-fill badges (degraded/fault) measure the on-fill ink vs the fill bg.
// Keep in sync with tokens.css (--ct-color-perf-*) and brand-colors.ts. ──
const PERF_PAIRS = [
  // LIGHT values (thermal-*-7 / gray-7):
  { name: 'perf-healthy  (light)', bg: '#ffffff', fg: '#047857' }, // normal-7
  { name: 'perf-watch    (light)', bg: '#ffffff', fg: '#A16207' }, // caution-7
  { name: 'perf-degraded (light)', bg: '#ffffff', fg: '#B45309' }, // warning-7
  { name: 'perf-fault    (light)', bg: '#ffffff', fg: '#B91C1C' }, // critical-6
  { name: 'perf-unrated  (light)', bg: '#ffffff', fg: '#495057' }, // gray-7
  // DARK values (lifted off the alarm bases so each clears AA on #1F1F1F):
  { name: 'perf-healthy  (dark)', bg: '#1F1F1F', fg: '#10B981' }, // normal-5
  { name: 'perf-watch    (dark)', bg: '#1F1F1F', fg: '#EAB308' }, // caution-4
  { name: 'perf-degraded (dark)', bg: '#1F1F1F', fg: '#F59E0B' }, // warning-5
  { name: 'perf-fault    (dark)', bg: '#1F1F1F', fg: '#F87171' }, // critical-3
  { name: 'perf-unrated  (dark)', bg: '#1F1F1F', fg: '#adb5bd' }, // gray-5
  // Solid-fill verdict badges (degraded/fault) — on-fill ink vs the fill bg.
  { name: 'perf-degraded fill (light)', bg: '#B45309', fg: '#ffffff' },
  { name: 'perf-fault    fill (light)', bg: '#B91C1C', fg: '#ffffff' },
  { name: 'perf-degraded fill (dark)', bg: '#F59E0B', fg: '#141414' },
  { name: 'perf-fault    fill (dark)', bg: '#F87171', fg: '#141414' },
]

// ── Non-text UI pairs — WCAG 1.4.11 (3:1). Skeleton fill vs panel surface. ──
// Hexes are the resolved values of the tokens.css var() references:
//   --ct-skeleton-base LIGHT = var(--mantine-color-gray-6) = #868e96
//   --ct-color-surface-panel LIGHT = #ffffff
//   --ct-skeleton-base DARK  = var(--mantine-color-dark-2) [tungstenDark] = #737373
//   --ct-color-surface-panel DARK  = tungstenDark[6] = #1F1F1F
// Keep these in sync with tokens.css and src/theme/brand-colors.ts.
const NONTEXT_PAIRS = [
  { name: 'skeleton-base/panel (light)', bg: '#ffffff', fg: '#868e96' },
  { name: 'skeleton-base/panel (dark)',  bg: '#1F1F1F', fg: '#737373' },
]
const NONTEXT_THRESHOLD = 3.0

// ── Adaptive Alert surfaces — WCAG AA (4.5:1). Mirrors the --ct-alert-* pairs
// in tokens.css consumed by the adaptive Alert resolver in createIotTheme.
// Hexes are the resolved Mantine shade values those tokens reference. Bright
// palettes use black text; mid/deep palettes deepen the background. ──
const ALERT_PAIRS = [
  { name: 'alert-orange (orange-6)', bg: '#fd7e14', fg: '#000000' },
  { name: 'alert-blue (blue-9)', bg: '#1864ab', fg: '#ffffff' },
  { name: 'alert-brand-blue (brand-blue-8)', bg: '#1864ab', fg: '#ffffff' },
  { name: 'alert-red (red-8)', bg: '#e03131', fg: '#ffffff' },
  { name: 'alert-gray (gray-7)', bg: '#495057', fg: '#ffffff' },
  { name: 'alert-green (green-9)', bg: '#2b8a3e', fg: '#000000' },
]

// ── Adaptive Badge/ThemeIcon/Button pairs — WCAG AA (4.5:1). Mirrors the
// --ct-adaptive-* pairs + palette `-contrast` overrides in tokens.css consumed
// by the adaptive resolvers in createIotTheme (light branch; dark uses the
// soft `*-light` tint and is out of scope here). Bright palettes keep their
// `filled` face with black ink; mid/deep palettes deepen to the first shade
// whose white ink clears AA. ──
const ADAPTIVE_PAIRS = [
  { name: 'adaptive-yellow (yellow-6)', bg: '#fab005', fg: '#000000' },
  { name: 'adaptive-lime (lime-6)', bg: '#82c91e', fg: '#000000' },
  { name: 'adaptive-orange (orange-6)', bg: '#fd7e14', fg: '#000000' },
  { name: 'adaptive-green (green-6)', bg: '#40c057', fg: '#000000' },
  { name: 'adaptive-red (red-8)', bg: '#e03131', fg: '#ffffff' },
  { name: 'adaptive-blue (blue-8)', bg: '#1971c2', fg: '#ffffff' },
  { name: 'adaptive-brand-blue (brand-blue-7)', bg: '#1971C2', fg: '#ffffff' },
  { name: 'adaptive-gray (gray-7)', bg: '#495057', fg: '#ffffff' },
  { name: 'adaptive-thermal-critical (crit-6)', bg: '#B91C1C', fg: '#ffffff' },
  { name: 'adaptive-thermal-warning (warn-6)', bg: '#D97706', fg: '#000000' },
  { name: 'adaptive-thermal-caution (caut-6)', bg: '#CA8A04', fg: '#000000' },
  { name: 'adaptive-thermal-normal (norm-7)', bg: '#047857', fg: '#ffffff' },
  { name: 'adaptive-thermal-offline (off-6)', bg: '#4B5563', fg: '#ffffff' },
]

// ── Outline-badge ink (--ct-outline-*) — WCAG AA (4.5:1). Text on the card
// surface per scheme (light #ffffff / dark tungstenDark[6] #1F1F1F). ──
const OUTLINE_PAIRS = [
  { name: 'outline-red (light, red-9)', bg: '#ffffff', fg: '#c92a2a' },
  { name: 'outline-blue (light, blue-9)', bg: '#ffffff', fg: '#1864ab' },
  { name: 'outline-green (light, norm-7)', bg: '#ffffff', fg: '#047857' },
  { name: 'outline-gray (light, gray-7)', bg: '#ffffff', fg: '#495057' },
  { name: 'outline-red (dark, red-4)', bg: '#1F1F1F', fg: '#ff8787' },
  { name: 'outline-blue (dark, blue-4)', bg: '#1F1F1F', fg: '#4dabf7' },
  { name: 'outline-green (dark, green-4)', bg: '#1F1F1F', fg: '#69db7c' },
  { name: 'outline-gray (dark, gray-4)', bg: '#1F1F1F', fg: '#ced4da' },
]


// ── Dimmed text vs the surfaces it sits on — WCAG AA (4.5:1). Mirrors the
// --mantine-color-dimmed overrides in tokens.css. Measured against the
// deepest-contrast-losing surface per scheme: light = app background
// (gray-1), dark = card surface (tungstenDark[6]); panel/white and the dark
// app background are strictly easier. ──
const DIMMED_PAIRS = [
  { name: 'dimmed/panel (light)', bg: '#ffffff', fg: '#5f6d7a' },
  { name: 'dimmed/app (light)', bg: '#f1f3f5', fg: '#5f6d7a' },
  { name: 'dimmed/panel (dark)', bg: '#1F1F1F', fg: '#8f8f8f' },
]

// ── Profile editor (--ct-color-protection-reduced, --ct-color-edit-changed) —
// WCAG AA (4.5:1). The less-protective marker is text on the card surface
// (light also on the app background, where the save bar summary sits); the
// changed-cell fill is measured with the input text drawn on it (light
// Mantine black, dark tungstenDark[0]). Keep in sync with tokens.css. ──
const EDITOR_PAIRS = [
  { name: 'protection-reduced/panel (light)', bg: '#ffffff', fg: '#9a3412' },
  { name: 'protection-reduced/app (light)', bg: '#f1f3f5', fg: '#9a3412' },
  { name: 'protection-reduced/panel (dark)', bg: '#1F1F1F', fg: '#fdba74' },
  { name: 'input text/edit-changed (light)', bg: '#e9ecef', fg: '#000000' },
  { name: 'input text/edit-changed (dark)', bg: '#2e2e2e', fg: '#E5E5E5' },
]

let failed = 0

function check(pairs, threshold, label) {
  console.log(`\n${label} (≥ ${threshold}:1)`)
  for (const p of pairs) {
    const ratio = hex(p.bg, p.fg)
    const ok = ratio >= threshold
    if (!ok) failed++
    console.log(
      `${ok ? 'PASS' : 'FAIL'}  ${p.name.padEnd(28)}  bg=${p.bg}  fg=${p.fg}  ratio=${ratio.toFixed(2)}:1`
    )
  }
}

check(TEXT_PAIRS, TEXT_THRESHOLD, 'Alarm text pairs — WCAG AA')
check(PERF_PAIRS, TEXT_THRESHOLD, 'Relative-performance verdict palette — WCAG AA')
check(ADAPTIVE_PAIRS, TEXT_THRESHOLD, 'Adaptive Badge/ThemeIcon/Button pairs — WCAG AA')
check(OUTLINE_PAIRS, TEXT_THRESHOLD, 'Outline-badge ink — WCAG AA')
check(DIMMED_PAIRS, TEXT_THRESHOLD, 'Dimmed text on its surfaces — WCAG AA')
check(ALERT_PAIRS, TEXT_THRESHOLD, 'Adaptive Alert surfaces — WCAG AA')
check(EDITOR_PAIRS, TEXT_THRESHOLD, 'Profile editor marks — WCAG AA')
check(NONTEXT_PAIRS, NONTEXT_THRESHOLD, 'Skeleton fill — WCAG 1.4.11 non-text')

if (failed > 0) {
  console.error(`\n${failed} contrast pair(s) failed.`)
  process.exit(1)
}
console.log('\nAll contrast pairs pass.')
