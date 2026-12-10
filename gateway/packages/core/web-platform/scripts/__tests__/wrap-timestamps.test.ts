// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import {
  GENERATOR_SUFFIXES,
  collectDateTimeFields,
  normalizeSchemaName,
  isDateTimeField,
  transformZod,
  transformTypes,
} from '../wrap-timestamps.mjs'

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

/** Minimal OpenAPI snapshot with three field shapes the script must handle. */
const FIXTURE_SPEC = {
  components: {
    schemas: {
      // Case 1: top-level direct date-time
      SensorViewModel: {
        properties: {
          lastSeen: { type: 'string', format: 'date-time' },
          name: { type: 'string' },
        },
      },
      // Case 2: nullable anyOf date-time
      AlarmEntry: {
        properties: {
          occurredAt: {
            anyOf: [{ type: 'string', format: 'date-time' }, { type: 'null' }],
          },
          message: { type: 'string' },
        },
      },
    },
  },
}

/**
 * Stub zod.gen.ts — four schema blocks: two base + two *Writable.
 * All datetime fields start unwrapped, matching fresh openapi-ts output.
 */
const FIXTURE_ZOD_SRC = `\
import { z } from 'zod'

export const zSensorViewModel = z.object({
    lastSeen: z.string().datetime(),
    name: z.string()
});

export const zSensorViewModelWritable = z.object({
    lastSeen: z.string().datetime(),
    name: z.string()
});

export const zAlarmEntry = z.object({
    occurredAt: z.union([
        z.string().datetime(),
        z.null()
    ]),
    message: z.string()
});

export const zAlarmEntryWritable = z.object({
    occurredAt: z.union([
        z.string().datetime(),
        z.null()
    ]),
    message: z.string()
});
`

/**
 * Stub types.gen.ts — four type blocks: two base + two *Writable.
 * All datetime fields start as `string`, matching fresh openapi-ts output.
 */
const FIXTURE_TYPES_SRC = `\
export type SensorViewModel = {
    lastSeen: string | null;
    name: string;
};

export type SensorViewModelWritable = {
    lastSeen: string | null;
    name: string;
};

export type AlarmEntry = {
    occurredAt: string | null;
    message: string;
};

export type AlarmEntryWritable = {
    occurredAt: string | null;
    message: string;
};
`

// ---------------------------------------------------------------------------
// GENERATOR_SUFFIXES
// ---------------------------------------------------------------------------

describe('GENERATOR_SUFFIXES', () => {
  it('includes Writable', () => {
    expect(GENERATOR_SUFFIXES).toContain('Writable')
  })
})

// ---------------------------------------------------------------------------
// isDateTimeField
// ---------------------------------------------------------------------------

describe('isDateTimeField', () => {
  it('returns true for direct date-time', () => {
    expect(isDateTimeField({ type: 'string', format: 'date-time' })).toBe(true)
  })

  it('returns true for nullable anyOf date-time', () => {
    expect(
      isDateTimeField({
        anyOf: [{ type: 'string', format: 'date-time' }, { type: 'null' }],
      })
    ).toBe(true)
  })

  it('returns false for plain string', () => {
    expect(isDateTimeField({ type: 'string' })).toBe(false)
  })

  it('returns false for non-string date-time', () => {
    expect(isDateTimeField({ type: 'integer', format: 'date-time' })).toBe(
      false
    )
  })
})

// ---------------------------------------------------------------------------
// normalizeSchemaName
// ---------------------------------------------------------------------------

describe('normalizeSchemaName', () => {
  it('lowercases runs of uppercase (e.g. KPI → Kpi)', () => {
    expect(normalizeSchemaName('SensorKPIResponse')).toBe('SensorKpiResponse')
  })

  it('handles all-uppercase acronyms (HTTP → Http)', () => {
    expect(normalizeSchemaName('HTTPError')).toBe('HttpError')
  })

  it('leaves already-PascalCase names unchanged', () => {
    expect(normalizeSchemaName('SensorViewModel')).toBe('SensorViewModel')
  })
})

// ---------------------------------------------------------------------------
// collectDateTimeFields
// ---------------------------------------------------------------------------

describe('collectDateTimeFields', () => {
  it('collects direct top-level date-time field', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    expect(fields.has('SensorViewModel.lastSeen')).toBe(true)
  })

  it('collects nullable anyOf date-time field', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    expect(fields.has('AlarmEntry.occurredAt')).toBe(true)
  })

  it('expands Writable variant for each date-time field (base case)', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    expect(fields.has('SensorViewModelWritable.lastSeen')).toBe(true)
  })

  it('expands Writable variant for nullable anyOf date-time field', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    expect(fields.has('AlarmEntryWritable.occurredAt')).toBe(true)
  })

  it('does NOT include non-datetime string fields', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    expect(fields.has('SensorViewModel.name')).toBe(false)
    expect(fields.has('SensorViewModelWritable.name')).toBe(false)
  })

  it('returns empty Set for a spec with no date-time fields', () => {
    const fields = collectDateTimeFields({
      components: {
        schemas: { Foo: { properties: { bar: { type: 'string' } } } },
      },
    })
    expect(fields.size).toBe(0)
  })

  it('returns empty Set for a spec with no components', () => {
    const fields = collectDateTimeFields({})
    expect(fields.size).toBe(0)
  })
})

// ---------------------------------------------------------------------------
// transformZod
// ---------------------------------------------------------------------------

describe('transformZod', () => {
  it('wraps every .datetime() with .transform(s => new Timestamp(s))', () => {
    const result = transformZod(FIXTURE_ZOD_SRC)
    const transformCount = (
      result.match(/\.datetime\(\)\.transform\(s => new Timestamp\(s\)\)/g) ??
      []
    ).length
    const datetimeCount = (result.match(/\.datetime\(\)/g) ?? []).length
    expect(transformCount).toBe(datetimeCount)
    expect(transformCount).toBeGreaterThan(0)
  })

  it('adds Timestamp import', () => {
    const result = transformZod(FIXTURE_ZOD_SRC)
    expect(result).toContain(
      "import { Timestamp } from '@iot/ui/shared/lib/timestamp'"
    )
  })

  it('is idempotent — running twice produces the same output as once', () => {
    const once = transformZod(FIXTURE_ZOD_SRC)
    const twice = transformZod(once)
    expect(twice).toBe(once)
  })

  it('honours a caller-supplied Timestamp import specifier', () => {
    const custom = "import { Timestamp } from '../../lib/timestamp'\n"
    const result = transformZod(FIXTURE_ZOD_SRC, custom)
    expect(result).toContain(custom.trimEnd())
    expect(result).not.toContain("from '@iot/ui/shared/lib/timestamp'")
  })

  it('wraps datetime in *Writable schema (the global regex catches all occurrences)', () => {
    const result = transformZod(FIXTURE_ZOD_SRC)
    expect(result).toContain(
      'export const zSensorViewModelWritable = z.object({'
    )
    // The Writable schema's lastSeen field must be wrapped
    expect(result).toMatch(
      /zSensorViewModelWritable[\s\S]*?lastSeen: z\.string\(\)\.datetime\(\)\.transform/
    )
  })
})

// ---------------------------------------------------------------------------
// transformTypes
// ---------------------------------------------------------------------------

describe('transformTypes', () => {
  it('rewrites direct date-time field to Timestamp in base type', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    const result = transformTypes(FIXTURE_TYPES_SRC, fields)
    expect(result).toMatch(
      /SensorViewModel = \{[\s\S]*?lastSeen: Timestamp \| null/
    )
  })

  it('rewrites nullable date-time field to Timestamp | null in base type', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    const result = transformTypes(FIXTURE_TYPES_SRC, fields)
    expect(result).toMatch(
      /AlarmEntry = \{[\s\S]*?occurredAt: Timestamp \| null/
    )
  })

  it('honours a caller-supplied Timestamp import specifier', () => {
    const custom = "import { Timestamp } from '../../lib/timestamp'\n"
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    const result = transformTypes(FIXTURE_TYPES_SRC, fields, custom)
    expect(result).toContain(custom.trimEnd())
    expect(result).not.toContain("from '@iot/ui/shared/lib/timestamp'")
  })

  it('rewrites *Writable direct date-time field to Timestamp', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    const result = transformTypes(FIXTURE_TYPES_SRC, fields)
    expect(result).toMatch(
      /SensorViewModelWritable = \{[\s\S]*?lastSeen: Timestamp \| null/
    )
  })

  it('rewrites *Writable nullable date-time field to Timestamp | null', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    const result = transformTypes(FIXTURE_TYPES_SRC, fields)
    expect(result).toMatch(
      /AlarmEntryWritable = \{[\s\S]*?occurredAt: Timestamp \| null/
    )
  })

  it('does NOT rewrite non-datetime string fields', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    const result = transformTypes(FIXTURE_TYPES_SRC, fields)
    expect(result).toContain('name: string;')
  })

  it('adds Timestamp import', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    const result = transformTypes(FIXTURE_TYPES_SRC, fields)
    expect(result).toContain(
      "import { Timestamp } from '@iot/ui/shared/lib/timestamp'"
    )
  })

  it('does not double-add the Timestamp import when already present', () => {
    const fields = collectDateTimeFields(FIXTURE_SPEC)
    const once = transformTypes(FIXTURE_TYPES_SRC, fields)
    const twice = transformTypes(once, fields)
    const importCount = (twice.match(/import \{ Timestamp \}/g) ?? []).length
    expect(importCount).toBe(1)
  })
})
