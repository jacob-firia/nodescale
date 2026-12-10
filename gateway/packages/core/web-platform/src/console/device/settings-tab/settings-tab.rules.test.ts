// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/** The Settings tab's pure rules: which settings it shows and what the checklist says. */
import { describe, expect, it } from 'vitest'

import { learnedAdvancedSchema } from '../../test-utils/device-fixtures'
import type {
  AdvancedValuesResponse,
  NodeChecklistResponse,
} from '../../../shared/api/generated/types.gen'
import {
  boxSettings,
  checklistHint,
  inServiceItem,
  isBand,
  isCommissioned,
  itemOfKind,
  labelUnder,
  nodeLocation,
  parseLocation,
  settingItem,
  settingsSections,
  unitTokens,
} from './settings-tab.rules'
import { NODE_SET } from '../../../shared/config'

function withCommission(): ReturnType<typeof learnedAdvancedSchema> {
  const schema = learnedAdvancedSchema()
  const set = schema.featureSets.climate!
  const second = { ...set.properties[1]!, name: 'level', key: 6 }
  set.properties = [
    ...set.properties,
    {
      ...second,
      hints: {
        ...second.hints!,
        label: 'Level',
        kind: 'setting',
        commission: true,
      },
    },
  ]
  return schema
}

const checklist = (
  complete: boolean,
  inService: 'done' | 'missing' | null
): NodeChecklistResponse => ({
  nodeId: 'N-9',
  complete,
  items: [
    {
      kind: 'name',
      label: 'Name',
      state: 'done',
      featureSet: null,
      propertyName: null,
      action: null,
    },
    ...(inService === null
      ? []
      : [
          {
            kind: 'in_service' as const,
            label: 'In service',
            state: inService,
            featureSet: null,
            propertyName: null,
            action: null,
          },
        ]),
  ],
})

describe('boxSettings', () => {
  it('lists commission settings first, then other writable settings, never read-only ones', () => {
    const names = boxSettings(withCommission()).map(s => [
      s.property.name,
      s.commission,
    ])
    expect(names).toEqual([
      ['level', true],
      ['interval', false],
    ])
  })
})

describe('the checklist is the one answer to "in service"', () => {
  it('leaves out the property the in-service item stands for', () => {
    // The checklist names it; the box never does.
    const inService = {
      kind: 'in_service' as const,
      label: 'In service',
      state: 'missing' as const,
      featureSet: 'climate',
      propertyName: 'level',
      action: null,
    }
    expect(
      boxSettings(withCommission(), inService).map(s => s.property.name)
    ).toEqual(['interval'])
  })

  it('reads the in-service item and the complete flag', () => {
    expect(inServiceItem(checklist(true, 'done'))?.state).toBe('done')
    expect(isCommissioned(checklist(true, 'done'))).toBe(true)
    expect(isCommissioned(checklist(false, 'missing'))).toBe(false)
  })

  it('has no in-service item for a kind with no service state', () => {
    expect(inServiceItem(checklist(true, null))).toBeNull()
  })
})

describe('parseLocation', () => {
  it('accepts a coordinate and refuses anything else', () => {
    expect(parseLocation('51.5', -0.12)).toEqual({ lat: 51.5, lng: -0.12 })
    expect(parseLocation('', 1)).toBeNull()
    expect(parseLocation(91, 0)).toBeNull()
    expect(parseLocation(0, 181)).toBeNull()
  })
})

describe('checklistHint', () => {
  it('says what makes each kind of item done', () => {
    expect(checklistHint({ kind: 'name' })).toBe(
      'Done once the device has a name of its own.'
    )
    expect(checklistHint({ kind: 'in_service' })).toBe(
      'Done once In service is switched on, below.'
    )
  })

  it("names the node's own value for a setting, when it reports one", () => {
    expect(checklistHint({ kind: 'setting' }, '10 s')).toBe(
      "Done once set here and confirmed by the node; the 10 s shown is the node's own."
    )
    expect(checklistHint({ kind: 'setting' })).toBe(
      'Done once set here and confirmed by the node.'
    )
  })
})

describe('nodeLocation', () => {
  const values = (
    lat: { desired: unknown; reported: unknown },
    lon: { desired: unknown; reported: unknown }
  ) =>
    ({
      online: true,
      quality: 'good',
      values: { [NODE_SET]: { lat, lon } },
    }) as unknown as AdvancedValuesResponse

  it('reads decimicrodegrees as degrees, to the six decimals shown', () => {
    expect(
      nodeLocation(
        values(
          { desired: null, reported: 400995390 },
          { desired: null, reported: -400244063 }
        )
      )
    ).toEqual({ saved: null, reported: { lat: 40.099539, lng: -40.024406 } })
  })

  it('tells a saved position from a reported one', () => {
    expect(
      nodeLocation(
        values(
          { desired: 400995390, reported: 0 },
          { desired: -400244063, reported: 0 }
        )
      )
    ).toEqual({ saved: { lat: 40.099539, lng: -40.024406 }, reported: null })
  })

  it('has no position before the node reports one', () => {
    expect(nodeLocation(undefined)).toEqual({ saved: null, reported: null })
  })
})

/**
 * A learned set with an alarm block: two measurements, a commissioned
 * interval, a switch, two thresholds and one band in both units.
 */
function alarmedSchema(alarms = true): ReturnType<typeof learnedAdvancedSchema> {
  const schema = learnedAdvancedSchema()
  const set = schema.featureSets.climate!
  const base = set.properties[1]!
  const prop = (
    name: string,
    key: number,
    hints: Partial<NonNullable<typeof base.hints>>
  ) => ({ ...base, name, key, hints: { ...base.hints!, ...hints } })
  set.hints = {
    ...set.hints!,
    alarms: alarms
      ? { state: 20, active: 21, rtn: 22, ack: 23, bits: null }
      : null,
  }
  set.properties = [
    prop('air', 1, { label: 'Air', unit: '°C', kind: 'measurement' }),
    prop('wet', 2, { label: 'Wetness', unit: '%RH', kind: 'measurement' }),
    prop('every', 3, { label: 'Every', unit: 's', kind: 'setting', commission: true }),
    prop('fan_on', 4, { label: 'Fan', unit: null, kind: 'setting' }),
    prop('air_high', 5, { label: 'High air alarm at', unit: '°C', kind: 'setting' }),
    prop('wet_low', 6, { label: 'Low wetness alarm at', unit: '%RH', kind: 'setting' }),
    prop('band', 7, { label: 'Alarm band', unit: '°C or %RH', kind: 'setting' }),
    prop('volts_high', 8, { label: 'High volts at', unit: 'V', kind: 'setting' }),
  ]
  for (const p of set.properties.slice(0, 2)) p.isWritable = false
  return schema
}

describe('settingsSections', () => {
  const names = (list: readonly { property: { name: string } }[]) =>
    list.map(s => s.property.name)

  it('puts a setting in its unit of a measurement under thresholds, the rest on the device', () => {
    const sections = settingsSections(alarmedSchema())
    expect(names(sections.commission)).toEqual(['every'])
    // A unit no measurement in the set has is the device's, not a threshold.
    expect(names(sections.device)).toEqual(['fan_on', 'volts_high'])
    expect(names(sections.thresholds)).toEqual(['air_high', 'wet_low', 'band'])
  })

  it('has no thresholds in a set without an alarm block', () => {
    const sections = settingsSections(alarmedSchema(false))
    expect(sections.thresholds).toEqual([])
    expect(names(sections.device)).toEqual([
      'fan_on',
      'air_high',
      'wet_low',
      'band',
      'volts_high',
    ])
  })

  it('reads a unit naming several, and knows a band by it', () => {
    expect(unitTokens('°C or %RH')).toEqual(['°C', '%RH'])
    expect(unitTokens('°C / %RH')).toEqual(['°C', '%RH'])
    expect(unitTokens(null)).toEqual([])
    const props = alarmedSchema().featureSets.climate!.properties
    expect(props.filter(isBand).map(p => p.name)).toEqual(['band'])
  })
})

describe('labelUnder', () => {
  it('drops the words the card title already says', () => {
    expect(labelUnder('Alarm hysteresis', 'Alarm thresholds')).toBe('Hysteresis')
    expect(labelUnder('Band', 'Alarm thresholds')).toBe('Band')
    // A label the title says whole keeps every word.
    expect(labelUnder('Alarm threshold', 'Alarm thresholds')).toBe('Alarm threshold')
  })
})

describe('checklist items by setting and kind', () => {
  it('finds the item a setting, the name or the switch stands for', () => {
    const interval = {
      kind: 'setting' as const,
      label: 'Sample interval',
      state: 'pending' as const,
      featureSet: 'climate',
      propertyName: 'interval',
      action: null,
    }
    const items = [...checklist(false, 'missing').items, interval]
    expect(itemOfKind(items, 'name')?.state).toBe('done')
    expect(itemOfKind(items, 'in_service')?.state).toBe('missing')
    expect(
      settingItem(items, { featureSet: 'climate', property: { name: 'interval' } })
    ).toBe(interval)
    expect(
      settingItem(items, { featureSet: 'climate', property: { name: 'fan' } })
    ).toBeNull()
    expect(itemOfKind(checklist(true, null).items, 'in_service')).toBeNull()
})
})
