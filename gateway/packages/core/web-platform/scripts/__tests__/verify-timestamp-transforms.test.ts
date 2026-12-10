// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import {
  collectZodTransformedFields,
  collectTsFieldTypes,
  crossCheckZodVsTypes,
} from '../verify-timestamp-transforms.mjs'

// ---------------------------------------------------------------------------
// Fixtures — aligned with the patterns wrap-timestamps.mjs produces
// ---------------------------------------------------------------------------

/** Correctly post-processed zod.gen.ts excerpt (base + Writable). */
const CLEAN_ZOD = `\
import { z } from 'zod'
import { Timestamp } from '@iot/web-platform/shared/lib'
export const zSensorViewModel = z.object({
    lastSeen: z.string().datetime().transform(s => new Timestamp(s)),
    name: z.string()
});

export const zSensorViewModelWritable = z.object({
    lastSeen: z.string().datetime().transform(s => new Timestamp(s)),
    name: z.string()
});

export const zAlarmEntry = z.object({
    occurredAt: z.union([
        z.string().datetime().transform(s => new Timestamp(s)),
        z.null()
    ]),
    message: z.string()
});

export const zAlarmEntryWritable = z.object({
    occurredAt: z.union([
        z.string().datetime().transform(s => new Timestamp(s)),
        z.null()
    ]),
    message: z.string()
});
`

/** Correctly post-processed types.gen.ts excerpt — all Timestamp, no string. */
const CLEAN_TYPES = `\
export type SensorViewModel = {
    lastSeen: Timestamp | null;
    name: string;
};

export type SensorViewModelWritable = {
    lastSeen: Timestamp | null;
    name: string;
};

export type AlarmEntry = {
    occurredAt: Timestamp | null;
    message: string;
};

export type AlarmEntryWritable = {
    occurredAt: Timestamp | null;
    message: string;
};
`

/**
 * Deliberately broken types.gen.ts — SensorViewModelWritable.lastSeen is
 * still `string | null` even though Zod transforms it to Timestamp.
 * This is the mismatch the check exists to catch.
 */
const BROKEN_TYPES = `\
export type SensorViewModel = {
    lastSeen: Timestamp | null;
    name: string;
};

export type SensorViewModelWritable = {
    lastSeen: string | null;
    name: string;
};

export type AlarmEntry = {
    occurredAt: Timestamp | null;
    message: string;
};

export type AlarmEntryWritable = {
    occurredAt: Timestamp | null;
    message: string;
};
`

// ---------------------------------------------------------------------------
// collectZodTransformedFields
// ---------------------------------------------------------------------------

describe('collectZodTransformedFields', () => {
  it('collects direct transform', () => {
    const result = collectZodTransformedFields(CLEAN_ZOD)
    expect(result.get('SensorViewModel')?.has('lastSeen')).toBe(true)
  })

  it('collects nullable union transform', () => {
    const result = collectZodTransformedFields(CLEAN_ZOD)
    expect(result.get('AlarmEntry')?.has('occurredAt')).toBe(true)
  })

  it('collects Writable variant direct transform', () => {
    const result = collectZodTransformedFields(CLEAN_ZOD)
    expect(result.get('SensorViewModelWritable')?.has('lastSeen')).toBe(true)
  })

  it('collects Writable variant nullable union transform', () => {
    const result = collectZodTransformedFields(CLEAN_ZOD)
    expect(result.get('AlarmEntryWritable')?.has('occurredAt')).toBe(true)
  })

  it('does NOT collect non-datetime fields', () => {
    const result = collectZodTransformedFields(CLEAN_ZOD)
    expect(result.get('SensorViewModel')?.has('name')).toBeFalsy()
  })
})

// ---------------------------------------------------------------------------
// collectTsFieldTypes
// ---------------------------------------------------------------------------

describe('collectTsFieldTypes', () => {
  it('reads Timestamp annotation from base type', () => {
    const result = collectTsFieldTypes(CLEAN_TYPES)
    expect(result.get('SensorViewModel')?.get('lastSeen')).toBe(
      'Timestamp | null'
    )
  })

  it('reads string annotation from broken *Writable type', () => {
    const result = collectTsFieldTypes(BROKEN_TYPES)
    expect(result.get('SensorViewModelWritable')?.get('lastSeen')).toBe(
      'string | null'
    )
  })

  it('reads non-datetime string annotation', () => {
    const result = collectTsFieldTypes(CLEAN_TYPES)
    expect(result.get('SensorViewModel')?.get('name')).toBe('string')
  })
})

// ---------------------------------------------------------------------------
// crossCheckZodVsTypes
// ---------------------------------------------------------------------------

describe('crossCheckZodVsTypes', () => {
  it('returns empty array when zod and TS agree (clean case)', () => {
    const zodFields = collectZodTransformedFields(CLEAN_ZOD)
    const tsFields = collectTsFieldTypes(CLEAN_TYPES)
    expect(crossCheckZodVsTypes(zodFields, tsFields)).toEqual([])
  })

  it('reports mismatch when TS has string where Zod has Timestamp', () => {
    const zodFields = collectZodTransformedFields(CLEAN_ZOD)
    const tsFields = collectTsFieldTypes(BROKEN_TYPES)
    const mismatches = crossCheckZodVsTypes(zodFields, tsFields)
    expect(mismatches.length).toBeGreaterThan(0)
    // The mismatch message must identify the offending type + field
    expect(
      mismatches.some(m => m.includes('SensorViewModelWritable.lastSeen'))
    ).toBe(true)
  })

  it('mismatch message mentions the string annotation', () => {
    const zodFields = collectZodTransformedFields(CLEAN_ZOD)
    const tsFields = collectTsFieldTypes(BROKEN_TYPES)
    const [msg] = crossCheckZodVsTypes(zodFields, tsFields).filter(m =>
      m.includes('SensorViewModelWritable')
    )
    expect(msg).toContain('string | null')
  })
})
