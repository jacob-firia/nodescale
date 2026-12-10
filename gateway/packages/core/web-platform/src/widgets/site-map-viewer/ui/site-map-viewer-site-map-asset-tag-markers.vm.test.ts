// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import type {
  AssetTagSummary,
  NodeSummaryFlat,
} from '../../../shared/api/generated/types.gen'

import {
  ringRadiusFor,
  seedAngleForAnchor,
  slotAngle,
} from '../lib/single-anchor-tag-fanout'

import { toAssetTagMarkerVMs } from './site-map-viewer-site-map-asset-tag-markers.vm'

// Builds a triangulated (multi-anchor) tag fixture. The site-map marker
// VM keys node-name resolution by `strongestDeviceId`, so
// the test passes the same MAC into both `lastSeenBy` and
// `strongestDeviceId` — matching the typical case where one node is
// both the most-recent reporter and the strongest observer.
const tag = (
  mac: string,
  lat: number | null,
  lng: number | null,
  observerDeviceId = '00:11:22:33:44:55',
  rssi = -42
): AssetTagSummary =>
  ({
    mac,
    firstSeenAt: '2026-04-29T09:59:00Z',
    lastSeenAt: '2026-04-29T10:00:00Z',
    lastSeenBy: observerDeviceId,
    strongestDeviceId: observerDeviceId,
    observingNodeCount: 2,
    strongestRssiDbm: rssi,
    position:
      lat == null || lng == null
        ? null
        : {
            lat,
            lng,
            method: 'weighted_centroid',
            nAnchors: 3,
            uncertaintyM: 5,
          },
  }) as unknown as AssetTagSummary

const wp = (
  id: string,
  macAddress: string,
  name: string
): NodeSummaryFlat =>
  ({
    id,
    macAddress,
    name,
    isTagNode: true,
  }) as NodeSummaryFlat

describe('toAssetTagMarkerVMs', () => {
  it('filters out tags with no position', () => {
    const tags = [tag('00:11', null, null), tag('00:22', 38.5, -77.0)]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms).toHaveLength(1)
    expect(vms[0]!.mac).toBe('00:22')
  })

  it('emits center as [lat, lng] tuple from position', () => {
    const tags = [tag('00:11', 38.5, -77.0)]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    const vm = vms[0]!
    if (vm.kind !== 'triangulated') throw new Error('expected triangulated')
    expect(vm.center).toEqual([38.5, -77.0])
  })

  it('formats MAC and RSSI labels', () => {
    const tags = [tag('0011223344FF', 38.5, -77.0, '00:11:22:33:44:55', -42)]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms[0]!.macFormatted).toBe('00:11:22:33:44:FF')
    expect(vms[0]!.rssiLabel).toBe('−42 dBm')
  })

  it('resolves node name from device_id', () => {
    const tags = [tag('0011223344FF', 38.5, -77.0)]
    const nodes = [wp('wp-uuid-1', '00:11:22:33:44:55', 'Row 14 Pole 6')]
    const vms = toAssetTagMarkerVMs({ tags, nodes })
    expect(vms[0]!.nodeName).toBe('Row 14 Pole 6')
  })

  it('falls back to device_id when node is unknown', () => {
    const tags = [tag('00:11', 38.5, -77.0, 'aa:bb:cc:dd:ee:ff')]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms[0]!.nodeName).toBe('aa:bb:cc:dd:ee:ff')
  })
})

// Single-anchor-proximity tag fixture. The marker VM groups these by
// `strongestDeviceId` (their visual anchor) so we set both observer
// fields to the same MAC.
const singleAnchorTag = (
  mac: string,
  observerDeviceId: string,
  anchorLat: number,
  anchorLng: number,
  rssi = -72
): AssetTagSummary =>
  ({
    mac,
    firstSeenAt: '2026-04-29T09:59:00Z',
    lastSeenAt: '2026-04-29T10:00:00Z',
    lastSeenBy: observerDeviceId,
    strongestDeviceId: observerDeviceId,
    observingNodeCount: 1,
    strongestRssiDbm: rssi,
    position: {
      lat: anchorLat,
      lng: anchorLng,
      method: 'single_anchor_proximity',
      nAnchors: 1,
      uncertaintyM: 0,
    },
  }) as unknown as AssetTagSummary

describe('toAssetTagMarkerVMs (single-anchor branch)', () => {
  it('emits a single-anchor VM with kind="single_anchor"', () => {
    const tags = [singleAnchorTag('00:11', 'aa:bb:cc:dd:ee:ff', 38.5, -77.0)]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms).toHaveLength(1)
    expect(vms[0]!.kind).toBe('single_anchor')
  })

  it('preserves triangulated kind for weighted_centroid tags', () => {
    const tags = [tag('00:11', 38.5, -77.0)]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms[0]!.kind).toBe('triangulated')
  })

  it('groups single-anchor tags by lastSeenBy and assigns evenly-spaced slot angles', () => {
    const anchor = 'aa:bb:cc:dd:ee:ff'
    const tags = [
      singleAnchorTag('00:01', anchor, 38.5, -77.0),
      singleAnchorTag('00:02', anchor, 38.5, -77.0),
      singleAnchorTag('00:03', anchor, 38.5, -77.0),
    ]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms).toHaveLength(3)
    const seed = seedAngleForAnchor(anchor)
    const expectedAngles = [
      slotAngle(seed, 0, 3),
      slotAngle(seed, 1, 3),
      slotAngle(seed, 2, 3),
    ]
    const observedAngles = vms.map(v =>
      v.kind === 'single_anchor' ? v.angleDeg : null
    )
    expect(observedAngles).toEqual(expectedAngles)
  })

  it('uses a wider ring radius as count grows', () => {
    const anchor = 'aa:bb:cc:dd:ee:ff'
    const tags = [
      singleAnchorTag('00:01', anchor, 38.5, -77.0),
      singleAnchorTag('00:02', anchor, 38.5, -77.0),
      singleAnchorTag('00:03', anchor, 38.5, -77.0),
      singleAnchorTag('00:04', anchor, 38.5, -77.0),
    ]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    for (const vm of vms) {
      if (vm.kind !== 'single_anchor')
        throw new Error('expected all single_anchor')
      expect(vm.ringRadiusPx).toBe(ringRadiusFor(4))
    }
  })

  it('sorts slot indices by tag MAC ascending', () => {
    const anchor = 'aa:bb:cc:dd:ee:ff'
    const tags = [
      singleAnchorTag('00:0c', anchor, 38.5, -77.0),
      singleAnchorTag('00:0a', anchor, 38.5, -77.0),
      singleAnchorTag('00:0b', anchor, 38.5, -77.0),
    ]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    const byMac = new Map(
      vms.map(v => [v.mac, v.kind === 'single_anchor' ? v.slotIndex : null])
    )
    expect(byMac.get('00:0a')).toBe(0)
    expect(byMac.get('00:0b')).toBe(1)
    expect(byMac.get('00:0c')).toBe(2)
  })

  it('exposes the anchor lat/lng for projection at render time', () => {
    const tags = [singleAnchorTag('00:01', 'aa:bb', 38.5, -77.0)]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    if (vms[0]!.kind !== 'single_anchor')
      throw new Error('expected single_anchor')
    expect(vms[0]!.anchorLatLng).toEqual([38.5, -77.0])
  })
})

// Fixture builder for typed/labelled tags
const typedTag = (
  mac: string,
  lat: number,
  lng: number,
  commissionedType: string | null,
  label: string | null = null,
  observerDeviceId = '00:11:22:33:44:55'
): AssetTagSummary =>
  ({
    mac,
    firstSeenAt: '2026-04-29T09:59:00Z',
    lastSeenAt: '2026-04-29T10:00:00Z',
    lastSeenBy: observerDeviceId,
    strongestDeviceId: observerDeviceId,
    observingNodeCount: 2,
    strongestRssiDbm: -55,
    commissionedType,
    label,
    position: {
      lat,
      lng,
      method: 'weighted_centroid',
      nAnchors: 3,
      uncertaintyM: 5,
    },
  }) as unknown as AssetTagSummary

describe('toAssetTagMarkerVMs — commissionedType and label', () => {
  it('passes commissionedType through to the VM', () => {
    const tags = [typedTag('00:11', 38.5, -77.0, 'survey')]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms[0]!.commissionedType).toBe('survey')
  })

  it('passes label through to the VM', () => {
    const tags = [typedTag('00:11', 38.5, -77.0, 'inspection', 'Crew Alpha')]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms[0]!.label).toBe('Crew Alpha')
  })

  it('sets commissionedType to null for an uncommissioned tag', () => {
    const tags = [typedTag('00:11', 38.5, -77.0, null)]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms[0]!.commissionedType).toBeNull()
  })

  it('sets label to null when no label is present', () => {
    const tags = [typedTag('00:11', 38.5, -77.0, 'construction', null)]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms[0]!.label).toBeNull()
  })

  it('propagates commissionedType on single-anchor VMs too', () => {
    const anchor = 'aa:bb:cc:dd:ee:ff'
    const tags = [
      {
        mac: '00:01',
        firstSeenAt: '2026-04-29T09:59:00Z',
        lastSeenAt: '2026-04-29T10:00:00Z',
        lastSeenBy: anchor,
        strongestDeviceId: anchor,
        observingNodeCount: 1,
        strongestRssiDbm: -72,
        commissionedType: 'inspection',
        label: 'Crew 1',
        position: {
          lat: 38.5,
          lng: -77.0,
          method: 'single_anchor_proximity',
          nAnchors: 1,
          uncertaintyM: 0,
        },
      } as unknown as AssetTagSummary,
    ]
    const vms = toAssetTagMarkerVMs({ tags, nodes: [] })
    expect(vms[0]!.commissionedType).toBe('inspection')
    expect(vms[0]!.label).toBe('Crew 1')
  })
})
