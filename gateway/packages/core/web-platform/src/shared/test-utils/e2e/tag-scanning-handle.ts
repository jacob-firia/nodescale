// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * TagScanningHandle — typed verbs for asset-tag mock control.
 *
 * Wraps a DeviceHandle and exposes the per-node tag commands as TS-typed
 * methods. Each verb routes through harness.transition(deviceId, command, args)
 * so the gateway sees the change after one poll cycle.
 *
 * Triggered scan-fault is deliberately omitted — the firmware does not raise
 * TAG_ALM_SCAN_FAULT; the verb
 * exists in the backend mock but is not tested here.
 */

import type { DeviceHandle } from './device-handle'

export class TagScanningHandle {
  constructor(private readonly node: DeviceHandle) {}

  /** Add (or refresh) a tag observation on this node's scanner. */
  async addObservation(tagMac: string, rssiDbm: number): Promise<void> {
    await this.node.harness.transition(
      this.node.mockNodeId,
      'add_tag_observation',
      {
        tag: tagMac,
        rssi: rssiDbm,
      }
    )
  }

  /** Update RSSI on an existing observation (no-op if not present). */
  async setRssi(tagMac: string, rssiDbm: number): Promise<void> {
    await this.node.harness.transition(this.node.mockNodeId, 'set_tag_rssi', {
      tag: tagMac,
      rssi: rssiDbm,
    })
  }

  /** Drop a single observation by MAC. */
  async removeObservation(tagMac: string): Promise<void> {
    await this.node.harness.transition(
      this.node.mockNodeId,
      'remove_tag_observation',
      { tag: tagMac }
    )
  }

  /** Drop all observations on this node. */
  async clearObservations(): Promise<void> {
    await this.node.harness.transition(
      this.node.mockNodeId,
      'clear_tag_observations'
    )
  }

  /** Toggle the firmware-side scan_en flag. */
  async setScanEnabled(enabled: boolean): Promise<void> {
    await this.node.harness.transition(
      this.node.mockNodeId,
      'set_tag_scan_enabled',
      { enabled }
    )
  }

  /** Set the firmware-side admission threshold (rssi_thresh, default −70 dBm). */
  async setFirmwareThreshold(rssiDbm: number): Promise<void> {
    await this.node.harness.transition(
      this.node.mockNodeId,
      'set_tag_rssi_thresh',
      { rssi: rssiDbm }
    )
  }

  /** Advance the simulated tag-mon clock to test eviction (tag_timeout). */
  async advanceTagClock(seconds: number): Promise<void> {
    await this.node.harness.transition(
      this.node.mockNodeId,
      'advance_tag_clock',
      { seconds }
    )
  }
}
