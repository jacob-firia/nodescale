// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device view-model fixtures for tests.
 *
 * Typed against the generated types on purpose: an untyped object literal
 * silently absorbs a field the backend adds or retires, so a fixture that
 * drifted would only surface at an assertion far away. With the annotation the
 * drift fails here, at the fixture. They are the parsed shapes, stamps as
 * Timestamps; the stub API (`api-stub.ts`) sends them as JSON.
 */
import { Timestamp } from '@iot/ui/shared/lib/timestamp'
import type {
  AdvancedSchemaResponse,
  AdvancedValuesResponse,
  GenericNodeViewModel,
  PropertyValueInfo,
  SetPropertyResponse,
} from '../../shared/api/generated/types.gen'

export function genericDevice(
  overrides: Partial<GenericNodeViewModel> = {}
): GenericNodeViewModel {
  return {
    kind: 'unknown',
    id: 'N-9',
    name: 'Loading Dock',
    macAddress: '00:1b:22:00:00:09',
    activeAlarmCount: 0,
    batteryLevel: null,
    batterySoc: 91,
    chargePhase: null,
    driftAlarms: [],
    expectedDownState: null,
    failedPolls: 0,
    meshRssi: -71,
    firmware: {
      mainCur: null,
      mainPct: null,
      mainSet: null,
      coprocCur: null,
      coprocPct: null,
      coprocSet: null,
    },
    hasUnacknowledged: false,
    isAdministrativelyEnabled: true,
    isCharging: null,
    isCommissioned: true,
    isDetached: false,
    hasAppSet: false,
    isIdentifying: false,
    isOnline: true,
    lastSeen: new Timestamp('2026-09-22T12:00:00Z'),
    lat: null,
    lng: null,
    lowBattLockout: null,
    maxFailedPolls: 3,
    nextPollAt: null,
    pollIntervalSec: 15,
    mesh: 'subghz',
    primaryStateLabel: 'Online',
    primaryStateReason: null,
    primaryStateReasonShort: null,
    primaryStateTone: 'success',
    quality: 'good',
    rssiPercent: 58,
    secondsSinceLastHeard: 5,
    signalStrength: null,
    nodeStatus: 'online',
    ...overrides,
  }
}

// ── Properties ───────────────────────────────────────────────────────────────

/** A small advanced schema: one sensor feature set with each kind of row. */
export function advancedSchema(nodeId = 'N-9'): AdvancedSchemaResponse {
  return {
    nodeId,
    timestamp: new Timestamp('2026-09-22T12:00:00Z'),
    featureSets: {
      envsns: {
        name: 'envsns',
        key: 40,
        description: 'Environmental sensor',
        origin: COMPILED,
        hints: null,
        properties: [
          {
            name: 'airTemp',
            key: 1,
            description: 'Air temperature',
            access: 'read',
            isWritable: false,
            propType: 'float',
            initValue: null,
            hints: null,
          },
          {
            name: 'tempHigh',
            key: 2,
            description: 'High temperature alarm threshold',
            access: 'read_write_nv',
            isWritable: true,
            propType: 'float',
            initValue: null,
            hints: null,
          },
          {
            name: 'ledOn',
            key: 3,
            description: 'Status LED',
            access: 'read_write',
            isWritable: true,
            propType: 'bool',
            initValue: null,
            hints: null,
          },
          {
            name: 'rawAdc',
            key: 4,
            description: 'Raw ADC reading, read on demand',
            access: 'read_vol',
            isWritable: false,
            propType: 'uint16',
            initValue: null,
            hints: null,
          },
        ],
      },
    },
  }
}

/** A set the gateway compiles in. */
export const COMPILED = {
  kind: 'compiled',
  app: null,
  version: null,
  bundleSha: null,
  schemaSha: null,
} as const

/**
 * An advanced schema with one learned set, `climate`, from an application's
 * bundle: labels, a unit, decimals, a range and enum labels in its hints.
 */
export function learnedAdvancedSchema(
  nodeId = 'N-9'
): AdvancedSchemaResponse {
  const none = {
    label: null,
    unit: null,
    decimals: null,
    min: null,
    max: null,
    enum: null,
    kind: null,
    writable: null,
    help: null,
    commission: null,
    bits: null,
  }
  return {
    nodeId,
    timestamp: new Timestamp('2026-09-22T12:00:00Z'),
    featureSets: {
      climate: {
        name: 'climate',
        key: 80,
        description: '',
        origin: {
          kind: 'learned',
          app: 'climate',
          version: '0.2.0',
          bundleSha: 'ab'.repeat(32),
          schemaSha: 'cd'.repeat(32),
        },
        hints: {
          label: 'Climate',
          help: 'Readings from the climate board',
          alarms: null,
        },
        properties: [
          {
            name: 'dew_point',
            key: 11,
            description: '',
            access: 'read',
            isWritable: false,
            propType: 'float',
            initValue: null,
            hints: {
              ...none,
              label: 'Dew point',
              unit: '°C',
              decimals: 1,
              kind: 'measurement',
            },
          },
          {
            name: 'interval',
            key: 4,
            description: '',
            access: 'read_write_nv',
            isWritable: true,
            propType: 'uint16',
            initValue: null,
            hints: {
              ...none,
              label: 'Sample interval',
              unit: 's',
              min: 5,
              max: 600,
              kind: 'setting',
            },
          },
          {
            name: 'fan',
            key: 5,
            description: '',
            access: 'read',
            isWritable: false,
            propType: 'uint8',
            initValue: null,
            hints: { ...none, label: 'Fan', enum: { '0': 'Off', '1': 'On' } },
          },
        ],
      },
    },
  }
}

export function propertyValue(
  overrides: Partial<PropertyValueInfo> = {}
): PropertyValueInfo {
  return {
    autoCaptured: false,
    desired: null,
    errorMessage: null,
    isPersistent: false,
    isVolatile: false,
    isWritable: false,
    pendingSince: null,
    reason: null,
    reported: null,
    reportedAt: null,
    sentAt: null,
    stuck: false,
    syncStatus: null,
    undoValue: null,
    ...overrides,
  }
}

export function advancedValues(
  overrides: Partial<AdvancedValuesResponse> = {}
): AdvancedValuesResponse {
  return {
    nodeId: 'N-9',
    timestamp: new Timestamp('2026-09-22T12:00:05Z'),
    online: true,
    quality: 'good',
    values: {
      envsns: {
        airTemp: propertyValue({ reported: 22.456 }),
        tempHigh: propertyValue({
          reported: 30,
          desired: 31,
          isWritable: true,
        }),
        ledOn: propertyValue({ reported: true, isWritable: true }),
        rawAdc: propertyValue({ reported: 1023, isVolatile: true }),
      },
    },
    ...overrides,
  }
}

export function setPropertyResponse(
  overrides: Partial<SetPropertyResponse> = {}
): SetPropertyResponse {
  return {
    status: 'queued',
    message: 'Queued for delivery',
    featureSet: 'envsns',
    propertyName: 'tempHigh',
    failedProperties: {},
    syncState: null,
    timestamp: new Timestamp('2026-09-22T12:00:06Z'),
    nodeId: 'N-9',
    ...overrides,
  }
}
