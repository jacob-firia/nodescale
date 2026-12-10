// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Semantic skeleton heights (Layer 0 of the skeleton stack).
 *
 * Each value is a CSS custom-property reference defined in `tokens.css`
 * (`--ct-skeleton-h-*`). The strings are usable directly as a Mantine
 * `<Skeleton>` `h` / `height` prop — Mantine passes them through to its
 * `--skeleton-height` var, which CSS resolves. There is no runtime JS beyond
 * passing the string through, so the actual value lives entirely in CSS and a
 * token change is a single edit in `tokens.css`.
 *
 * This is the single source of truth for skeleton dimensions. Never hardcode
 * skeleton pixel heights at call sites — the later `eslint-enforcement-naming`
 * feature lints raw `h={NN}` on `<Skeleton>` against this contract.
 */
export const SKELETON_H = {
  textSm: 'var(--ct-skeleton-h-text-sm)',
  text: 'var(--ct-skeleton-h-text)',
  textLg: 'var(--ct-skeleton-h-text-lg)',
  title: 'var(--ct-skeleton-h-title)',
  stat: 'var(--ct-skeleton-h-stat)',
  row: 'var(--ct-skeleton-h-row)',
  chartSm: 'var(--ct-skeleton-h-chart-sm)',
  chart: 'var(--ct-skeleton-h-chart)',
  chartLg: 'var(--ct-skeleton-h-chart-lg)',
} as const

export type SkeletonHeightToken = keyof typeof SKELETON_H
