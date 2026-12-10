// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * E2E test constants that hold for any device kind.
 *
 * The split from the app's kind-specific constants follows the two OpenAPI
 * snapshots rather than intuition: a value belongs here when the endpoint or
 * feature set it describes appears in `demo.openapi.json`, and in the pack's
 * half when it appears only in the pack's own snapshot. That is why the alarm
 * *state* enum is here while every kind's own alarm *bit* table is
 * not — `alarm` and `alarms_active` are fields on any feature set, but which
 * bits mean what is a property of a specific product's firmware.
 */

/** Alarm states — the `alarm` field on any feature set. */
export const ALARM_STATE = {
  NO_ALARM: 0,
  ALARM: 1,
  UNKNOWN: 2,
  RTN: 3,
} as const

/**
 * Node alarm bits (node.alarms_active bitmask). `node` is the feature set
 * every mesh node carries regardless of what it is, so its bits are generic in
 * the way the per-kind tables are not.
 */
export const NODE_ALARM = {
  LOW_BATTERY: 0,
} as const

/**
 * Charge phase (pwr.chgStat) — maps to PowerStatus.charge_phase labels.
 * Generic by the spec test above: `PowerStatus` and `ChargePhase` are declared
 * in both snapshots, where a pack's own schemas are declared only in the
 * pack's.
 */
export const CHARGE_PHASE = {
  NOT_CHARGING: 0,
  TRICKLE: 1,
  PRE_CHARGE: 2,
  FAST_CC: 3,
  TAPER_CV: 4,
  RESERVED: 5,
  TOP_OFF: 6,
  DONE: 7,
} as const

/** Power fault bits (pwr.faults bitmask) — bit positions 1-7. */
export const PWR_FAULT = {
  VDRV_FLT: 1,
  CHG_TMO: 2,
  THERM_SHDN: 3,
  BAT_OV: 4,
  BAT_OCP: 5,
  VIN_OV: 6,
  VIN_UV: 7,
} as const

/**
 * Default `waitFor` timeout for E2E tests — the one knob for the whole tier.
 *
 * Sized for the slowest legitimate case rather than the typical one. The tier
 * drives its own poll clock, so wall-clock timeouts are the one place machine
 * speed leaks back in, and the budget leaves enough headroom that it cannot
 * decide an outcome; the price is that a genuinely failing test takes this
 * long to say so.
 */
export const E2E_TIMEOUT = 15_000
