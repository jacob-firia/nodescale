// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device handle every kind's handle is built from — mirrors Python
 * NodeHandle (gateway-server/tests/e2e/conftest.py).
 *
 * A handle wraps the raw FrontendE2EHarness with typed verb methods. All verb
 * methods call transition() internally (setNodeState + poll + refetch). For
 * multi-property atomic setup, use batch().
 *
 * Only the feature sets every mesh node carries are modelled here — `node`
 * (identity, sync, elevation) and `pwr` (battery, charging, faults), both
 * declared in the demo snapshot. A kind's own feature sets (`envsns`, or a
 * pack's own sets) belong to whichever pack contributes that kind, which is why
 * `setAlarm` takes the owning feature set as a required argument rather than
 * defaulting to one product's.
 */

import type { FrontendE2EHarness } from './harness'
import { ALARM_STATE } from './constants'
import { NODE_SET } from '../../config'

export class DeviceHandle {
  private _alarmActive: Record<string, number> = {}
  private _alarmRtn: Record<string, number> = {}

  constructor(
    readonly harness: FrontendE2EHarness,
    readonly mockNodeId: string,
    readonly nodeId: string
  ) {}

  // --- Low-level ---

  /** Set a raw feature property and propagate (setNodeState + poll + refetch). */
  async setProperty(
    feature: string,
    prop: string,
    value: unknown
  ): Promise<void> {
    await this.harness.transition(this.mockNodeId, 'set_property', {
      feature,
      prop,
      value,
    })
  }

  /**
   * Set multiple properties atomically — all setNodeState calls first, then
   * one force-read + poll + refetch cycle for the batch.
   *
   * This verb's contract is "make these values observable", which takes two
   * things a bare `poll()` does not give:
   *
   * 1. **The poll retries until *this* node answers**, matching what
   *    `transition` (and therefore `setProperty`) already does. A CoAP poll
   *    can time out, and when it does the properties sit on the mock unread
   *    while the caller renders the pre-batch values. Nothing later in a test
   *    drives another poll, so a `waitFor` around the new values spends its
   *    whole budget and fails on data the gateway was never asked for — which
   *    is how one test in a file failed per run, a different one each time.
   * 2. **A force-read for exactly the properties set.** The mock reproduces
   *    the firmware's reporting deadband, so a FLOAT set close to the value
   *    the mock generated is *correctly* omitted from the differential report
   *    and the gateway keeps serving the old one. Setting `pwr.iIn` to 1.2
   *    over a generated 1.14 read back 1.14 — a number nothing in the test
   *    produced.
   *
   * The deadband itself is deliberate and stays: a test of device drift drives
   * a raw `set_property` through `harness.transition` to simulate a
   * sub-deadband change and asserts the twin does not move. Same write,
   * opposite intent — so the bypass lives here, in the verb that means "report
   * this", rather than in the mock, which cannot tell the two apart.
   */
  async batch(
    ops: Array<{ feature: string; prop: string; value: unknown }>
  ): Promise<void> {
    const targets: Record<string, string[]> = {}
    for (const op of ops) {
      await this.harness.setNodeState(this.mockNodeId, 'set_property', {
        feature: op.feature,
        prop: op.prop,
        value: op.value,
      })
      ;(targets[op.feature] ??= []).push(op.prop)
    }
    await this.harness.forceRead(this.mockNodeId, targets)
    await this.harness.pollUntilResponsive(this.mockNodeId)
    await this.harness.refetch()
  }

  // --- Connectivity ---

  async goOnline(): Promise<void> {
    await this.harness.transition(this.mockNodeId, 'set_online', {
      online: true,
    })
  }

  async goOffline(): Promise<void> {
    await this.harness.transition(this.mockNodeId, 'set_online', {
      online: false,
    })
  }

  // --- Battery ---

  async setBattery(soc: number): Promise<void> {
    await this.harness.transition(this.mockNodeId, 'set_battery', { soc })
  }

  // --- Power ---

  /**
   * Set several `pwr` properties at once, by property name: the readings and
   * settings the data model gives the set (`vBat`, `batSoc`, `faults`, ...).
   */
  async setPower(
    overrides: Readonly<Record<string, number | boolean>>
  ): Promise<void> {
    const ops = Object.entries(overrides).map(([prop, value]) => ({
      feature: 'pwr',
      prop,
      value,
    }))
    await this.batch(ops)
  }

  // --- System ---

  async setUtcSync(synced: boolean): Promise<void> {
    await this.setProperty(NODE_SET, 'utcSync', synced)
  }

  async setElevation(millimeters: number): Promise<void> {
    await this.setProperty(NODE_SET, 'elevation', millimeters)
  }

  /**
   * Drive OTA download progress for one of a node's two processors.
   *
   * Generic despite reading as kind-specific: `fwMainPct` / `fwCoprocPct` are
   * declared on the *base* mock node (`simulation/mock/core/base_node.py`), read
   * by `core/devices/entities/node_entity.py`, and the firmware schemas they
   * feed are in the demo snapshot — so every mesh node reports them and a build
   * with no pack registered still runs a rollout.
   */
  async setFirmwareProgress(
    processor: 'main' | 'coproc',
    pct: number
  ): Promise<void> {
    const prop = processor === 'main' ? 'fwMainPct' : 'fwCoprocPct'
    await this.setProperty(NODE_SET, prop, pct)
  }

  // --- Alarms ---

  /**
   * Activate or deactivate an alarm bit. Manages the bitmask internally
   * so callers pass named constants, not raw bit math.
   *
   * @param bit - Alarm bit position (a kind's own table, e.g.
   *   ENVSNS_ALM_TEMP_HIGH)
   * @param active - true to activate, false to deactivate
   * @param featureSet - Feature set owning the alarm ("envsns", …).
   *   Required here: which feature sets exist is a property of the kinds a pack
   *   contributes, so a subclass that knows its kind supplies the default.
   */
  async setAlarm(
    bit: number,
    active: boolean,
    featureSet: string
  ): Promise<void> {
    let mask = this._alarmActive[featureSet] ?? 0
    if (active) {
      mask |= 1 << bit
    } else {
      mask &= ~(1 << bit)
    }
    this._alarmActive[featureSet] = mask

    await this.batch([
      { feature: featureSet, prop: 'alarms_active', value: mask },
      {
        feature: featureSet,
        prop: 'alarm',
        value: mask ? ALARM_STATE.ALARM : ALARM_STATE.NO_ALARM,
      },
    ])
  }

  /**
   * Clear an active alarm and transition it to return-to-normal (RTN).
   * Sets alarms_active, alarms_rtn, and alarm state atomically.
   */
  async clearAlarmToRtn(bit: number, featureSet: string): Promise<void> {
    // Clear active
    let activeMask = this._alarmActive[featureSet] ?? 0
    activeMask &= ~(1 << bit)
    this._alarmActive[featureSet] = activeMask

    // Set RTN
    let rtnMask = this._alarmRtn[featureSet] ?? 0
    rtnMask |= 1 << bit
    this._alarmRtn[featureSet] = rtnMask

    await this.batch([
      { feature: featureSet, prop: 'alarms_active', value: activeMask },
      { feature: featureSet, prop: 'alarms_rtn', value: rtnMask },
      {
        feature: featureSet,
        prop: 'alarm',
        value: activeMask ? ALARM_STATE.ALARM : ALARM_STATE.RTN,
      },
    ])
  }

  /** Reset internal bitmask tracking. Called from test resetAll() hooks. */
  resetAlarmState(): void {
    this._alarmActive = {}
    this._alarmRtn = {}
  }
}
