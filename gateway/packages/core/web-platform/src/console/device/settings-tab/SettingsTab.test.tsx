// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device Settings tab against a stubbed gateway (jsdom), beside the tab's
 * "N left" badge: a setting saved here is written through the node's property
 * route and the checklist is read again at once, so its item and the badge
 * move together; and the in-service switch asks first, naming the node, and
 * sends nothing until that is confirmed.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  cleanup,
  screen,
  waitFor,
  within,
} from '../../../shared/test-utils/render'
import userEvent from '@testing-library/user-event'

import {
  signInAs,
  signOut,
} from '../../../shared/test-utils/sign-in-as'

import type {
  ChecklistItem,
  NodeChecklistResponse,
} from '../../../shared/api/generated/types.gen'
import { envelope, stubApi, type StubRoute } from '../../test-utils/api-stub'
import {
  advancedValues,
  genericDevice,
  learnedAdvancedSchema,
  propertyValue,
  setPropertyResponse,
} from '../../test-utils/device-fixtures'
import { renderWithApp } from '../../test-utils/render'
import { SettingsLeft } from './SettingsLeft'
import { SettingsTab } from './SettingsTab'

afterEach(cleanup)

// The confirm dialog, recorded: the test reads what it says and picks a button.
interface Confirm {
  readonly title: string
  readonly message: string
  readonly confirmLabel?: string
  readonly onConfirm: () => void
  readonly onCancel?: () => void
}
const confirms: Confirm[] = []
function onlyConfirm(): Confirm {
  expect(confirms).toHaveLength(1)
  const [asked] = confirms
  if (asked === undefined) throw new Error('no confirm was asked')
  return asked
}
vi.mock('../../../shared/lib', async importOriginal => ({
  ...(await importOriginal<object>()),
  openConfirmModal: (options: Confirm) => {
    confirms.push(options)
  },
}))

const ID = 'N-9'
const BASE = `/v1/nodes/${ID}`
const CHECKLIST = `/v1/commissioning/${ID}/checklist`

function item(
  kind: ChecklistItem['kind'],
  label: string,
  state: ChecklistItem['state'],
  property: { featureSet: string; propertyName: string } | null = null
): ChecklistItem {
  return {
    kind,
    label,
    state,
    featureSet: property?.featureSet ?? null,
    propertyName: property?.propertyName ?? null,
    action: null,
  }
}

/** The unfinished node: named, its sample interval and service still to do. */
function checklist(
  interval: ChecklistItem['state'],
  inService: ChecklistItem['state'] = 'missing'
): NodeChecklistResponse {
  return {
    nodeId: ID,
    complete: interval === 'done' && inService === 'done',
    items: [
      item('name', 'Name', 'done'),
      item('setting', 'Sample interval', interval, {
        featureSet: 'climate',
        propertyName: 'interval',
      }),
      item('in_service', 'In service', inService),
    ],
  }
}

function routes(extra: Record<string, StubRoute> = {}): Record<string, StubRoute> {
  return {
    [CHECKLIST]: { status: 200, body: envelope(checklist('missing')) },
    [`${BASE}/advanced/schema`]: {
      status: 200,
      body: envelope(learnedAdvancedSchema(ID)),
    },
    [`${BASE}/advanced/values`]: {
      status: 200,
      body: envelope(
        advancedValues({
          values: {
            climate: {
              interval: propertyValue({ reported: 60, isWritable: true }),
            },
          },
        })
      ),
    },
    ...extra,
  }
}

// The device view model says it is commissioned; the tab must take service from the checklist.
const device = genericDevice({ id: ID, name: 'Shipping Office', isCommissioned: true })

function renderTab() {
  return renderWithApp(
    <>
      <SettingsLeft deviceId={ID} />
      <SettingsTab device={device} />
    </>
  )
}

function calls(fetchMock: ReturnType<typeof stubApi>, method: string, path: string) {
  return fetchMock.mock.calls.filter(
    ([url, init]) =>
      String(url).endsWith(path) &&
      ((init as RequestInit | undefined)?.method ?? 'GET').toUpperCase() === method
  ).length
}

afterEach(() => {
  confirms.length = 0
  vi.unstubAllGlobals()
  signOut()
})

describe('SettingsTab', () => {
  it('writes a setting through its property route, and the item and the badge follow the checklist', async () => {
    signInAs('operator')
    const user = userEvent.setup()
    // The checklist the gateway serves: the interval is done once the write lands.
    let written = false
    const patch = vi.fn(() => {
      written = true
      return {
        status: 200,
        body: envelope(
          setPropertyResponse({
            featureSet: 'climate',
            propertyName: 'interval',
            nodeId: ID,
          })
        ),
      }
    })
    const fetchMock = stubApi(
      routes({
        [CHECKLIST]: () => ({
          status: 200,
          body: envelope(checklist(written ? 'done' : 'missing')),
        }),
        [`PATCH ${BASE}/advanced/properties/climate/interval`]: patch,
      })
    )
    renderTab()

    expect(await screen.findByLabelText('2 left to set up')).toHaveTextContent(
      '2 left'
    )
    await user.click(
      await screen.findByRole('button', { name: 'Change interval' })
    )
    const input = screen.getByRole('textbox', { name: 'interval' })
    await user.clear(input)
    await user.type(input, '30{Enter}')

    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1))
    expect(patch).toHaveBeenCalledWith(expect.objectContaining({ value: 30 }))
    // Read again at once, not at the next poll: the badge drops by one.
    expect(await screen.findByLabelText('1 left to set up')).toHaveTextContent(
      '1 left'
    )
    expect(calls(fetchMock, 'GET', CHECKLIST)).toBeGreaterThan(1)
  })

  it('asks before putting the node in service, naming it, and sends only on confirm', async () => {
    signInAs('operator')
    const user = userEvent.setup()
    const patch = vi.fn(() => ({
      status: 200,
      body: envelope({
        status: 'success',
        nodeId: ID,
        isCommissioned: true,
        commissionedBy: 'operator',
        deviceWriteStatus: 'queued',
        message: 'ok',
      }),
    }))
    const fetchMock = stubApi(routes({ [`PATCH ${BASE}/commissioned`]: patch }))
    renderTab()

    const toggle = await screen.findByRole('switch', { name: 'In service' })
    await user.click(toggle)

    const asked = onlyConfirm()
    expect(asked.title).toBe('Put Shipping Office in service?')
    expect(asked.message).toContain('Shipping Office')
    expect(asked.confirmLabel).toBe('Put in service')
    // Asked, not yet sent.
    expect(calls(fetchMock, 'PATCH', `${BASE}/commissioned`)).toBe(0)

    asked.onConfirm()
    await waitFor(() => expect(patch).toHaveBeenCalledTimes(1))
    expect(patch).toHaveBeenCalledWith(
      expect.objectContaining({ isCommissioned: true })
    )
  })

  it('sends nothing and leaves the switch off when the confirm is cancelled', async () => {
    signInAs('operator')
    const user = userEvent.setup()
    const fetchMock = stubApi(routes())
    renderTab()

    const toggle = await screen.findByRole('switch', { name: 'In service' })
    await user.click(toggle)
    onlyConfirm().onCancel?.()

    expect(toggle).not.toBeChecked()
    expect(calls(fetchMock, 'PATCH', `${BASE}/commissioned`)).toBe(0)
  })

  it('shows a viewer every setting, disabled, and says which role can change them', async () => {
    signInAs('viewer')
    stubApi(routes())
    renderTab()

    expect(
      await screen.findByRole('switch', { name: 'In service' })
    ).toBeDisabled()
    expect(
      await screen.findByRole('button', { name: 'Change interval' })
    ).toBeDisabled()
    expect(screen.getByRole('textbox', { name: 'Node name' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Save location' })).toBeDisabled()
    expect(screen.getAllByText(/operator role/).length).toBeGreaterThan(0)
  })

  it('shows the settings the schema calls settings, with a value on its way', async () => {
    signInAs('operator')
    stubApi(
      routes({
        [`${BASE}/advanced/values`]: {
          status: 200,
          body: envelope(
            advancedValues({
              values: {
                climate: {
                  interval: propertyValue({
                    reported: 60,
                    desired: 30,
                    isWritable: true,
                  }),
                },
              },
            })
          ),
        },
      })
    )
    renderTab()

    expect(await screen.findByText('Sending 30 s')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Change interval' })
    ).toBeEnabled()
    // A read-only property and one with no setting hint get no row.
    expect(screen.queryByRole('button', { name: 'Change dew_point' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Change fan' })).toBeNull()
  })

  // The value a to-do setting shows is the node's own, not one the operator
  // set; the row says so after a middle dot, exactly as the board draws it.
  it("marks a to-do setting's value as the node's own", async () => {
    signInAs('operator')
    stubApi(routes())
    renderTab()

    expect(await screen.findByText('60 s · node’s own')).toBeInTheDocument()
  })

  it('takes "in service" from the checklist, not the device view model', async () => {
    signInAs('operator')
    stubApi(routes())
    renderTab()

    expect(
      await screen.findByRole('switch', { name: 'In service' })
    ).not.toBeChecked()
  })

  it('shows no Service card for a kind with no service state', async () => {
    signInAs('operator')
    const noService = checklist('missing')
    stubApi(
      routes({
        [CHECKLIST]: {
          status: 200,
          body: envelope({
            ...noService,
            items: noService.items.filter(i => i.kind !== 'in_service'),
          }),
        },
      })
    )
    renderTab()

    await screen.findByRole('button', { name: 'Change interval' })
    expect(screen.queryByRole('switch', { name: 'In service' })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Service' })).toBeNull()
  })

  it("shows the gateway's reason when it refuses a setting", async () => {
    signInAs('operator')
    const user = userEvent.setup()
    stubApi(
      routes({
        [`PATCH ${BASE}/advanced/properties/climate/interval`]: {
          status: 400,
          body: {
            type: 'urn:problem-type:invalid-property-value',
            title: 'Invalid property value',
            status: 400,
            detail: 'interval: must be between 5 and 600',
          },
        },
      })
    )
    renderTab()

    await user.click(
      await screen.findByRole('button', { name: 'Change interval' })
    )
    const input = screen.getByRole('textbox', { name: 'interval' })
    await user.clear(input)
    await user.type(input, '99999{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'interval: must be between 5 and 600'
    )
  })

  it('shows the alarm thresholds, with the band, in their own card', async () => {
    signInAs('operator')
    const schema = learnedAdvancedSchema(ID)
    const set = schema.featureSets.climate!
    const [measurement, interval] = set.properties
    const setting = (name: string, key: number, label: string, unit: string) => ({
      ...interval!,
      name,
      key,
      hints: { ...interval!.hints!, label, unit, min: null, max: null, decimals: 1 },
    })
    set.hints = {
      ...set.hints!,
      alarms: { state: 20, active: 21, rtn: 22, ack: 23, bits: null },
    }
    // A band is a threshold when each of its units is a measurement's.
    const humidity = {
      ...measurement!,
      name: 'rh',
      key: 12,
      hints: { ...measurement!.hints!, label: 'Humidity', unit: '%RH' },
    }
    set.properties = [
      measurement!,
      humidity,
      interval!,
      setting('dew_high', 7, 'High dew point alarm at', '°C'),
      setting('alarm_hyst', 8, 'Alarm hysteresis', '°C or %RH'),
    ]
    stubApi(
      routes({
        [`${BASE}/advanced/schema`]: { status: 200, body: envelope(schema) },
        [`${BASE}/advanced/values`]: {
          status: 200,
          body: envelope(
            advancedValues({
              values: {
                climate: {
                  interval: propertyValue({ reported: 60, isWritable: true }),
                  dew_high: propertyValue({ reported: 30, isWritable: true }),
                  alarm_hyst: propertyValue({ reported: 1, isWritable: true }),
                },
              },
            })
          ),
        },
      })
    )
    renderTab()

    const thresholds = await screen.findByRole('region', {
      name: 'Alarm thresholds',
    })
    expect(
      within(thresholds).getByRole('button', { name: 'Change dew_high' })
    ).toBeEnabled()
    expect(within(thresholds).getByText('30.0 °C')).toBeInTheDocument()
    // The band reads in each of its units, whatever the device's kind.
    expect(within(thresholds).getByText('1.0 °C / 1.0 %RH')).toBeInTheDocument()
    expect(
      within(thresholds).getByText(/Hysteresis is the return-to-normal band/)
    ).toBeInTheDocument()
    // The interval is the device's, not a threshold.
    expect(
      within(thresholds).queryByRole('button', { name: 'Change interval' })
    ).toBeNull()
  })

  it('says nothing about roles to a role that can change the settings', async () => {
    signInAs('operator')
    stubApi(routes())
    renderTab()

    expect(
      await screen.findByRole('switch', { name: 'In service' })
    ).toBeEnabled()
    expect(screen.queryByText(/operator role/)).toBeNull()
  })
})
