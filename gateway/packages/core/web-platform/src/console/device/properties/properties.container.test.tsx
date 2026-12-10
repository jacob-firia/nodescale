// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Properties tab against a stubbed gateway API (jsdom): the table, search,
 * Refresh, an inline edit through PATCH, a refused write, the offline rule and
 * the force-read of a volatile property.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  cleanup,
  screen,
  waitFor,
  within,
} from '../../../shared/test-utils/render'
import userEvent from '@testing-library/user-event'

import { signInAs, signOut } from '../../../shared/test-utils/sign-in-as'

import { envelope, stubApi, type StubRoute } from '../../test-utils/api-stub'
import {
  advancedSchema,
  advancedValues,
  learnedAdvancedSchema,
  propertyValue,
  setPropertyResponse,
} from '../../test-utils/device-fixtures'
import { renderWithApp } from '../../test-utils/render'
import { PropertiesContainer } from './properties.container'

afterEach(cleanup)

const BASE = '/v1/nodes/N-9'

function routes(
  extra: Record<string, StubRoute> = {},
  online = true
): Record<string, StubRoute> {
  return {
    [`${BASE}/advanced/schema`]: {
      status: 200,
      body: envelope(advancedSchema()),
    },
    [`${BASE}/advanced/values`]: {
      status: 200,
      body: envelope(advancedValues({ online })),
    },
    ...extra,
  }
}

function row(name: string): HTMLElement {
  const cell = screen.getByText(name, { selector: 'p' })
  return cell.closest('tr') as HTMLElement
}

afterEach(() => {
  vi.unstubAllGlobals()
  signOut()
})

describe('PropertiesContainer', () => {
  it('lists each property with its type, access, reported and target values', async () => {
    stubApi(routes())
    renderWithApp(<PropertiesContainer deviceId="N-9" />)

    expect(await screen.findByText('airTemp')).toBeInTheDocument()
    const temp = row('tempHigh')
    expect(within(temp).getByText('float')).toBeInTheDocument()
    expect(within(temp).getByText('RW-NV')).toBeInTheDocument()
    expect(within(temp).getByText('30.00')).toBeInTheDocument()
    expect(within(temp).getByText('31.00')).toBeInTheDocument()
    expect(within(row('airTemp')).getByText('22.46')).toBeInTheDocument()
    expect(within(row('ledOn')).getByText('true')).toBeInTheDocument()
    const header = screen.getByRole('button', { expanded: true })
    expect(header).toHaveTextContent('4 properties')
    expect(header).toHaveTextContent('2 writable')
  })

  it('filters by name or description and says when nothing matches', async () => {
    const user = userEvent.setup()
    stubApi(routes())
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    const search = await screen.findByRole('textbox', {
      name: 'Search properties',
    })

    await user.type(search, 'led')
    expect(screen.getByText('ledOn')).toBeInTheDocument()
    expect(screen.queryByText('airTemp')).not.toBeInTheDocument()

    await user.clear(search)
    await user.type(search, 'zzz')
    expect(screen.getByText(/No properties match/)).toBeInTheDocument()
  })

  it('writes the polled values from Refresh straight into the table', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi(
      routes({
        [`POST ${BASE}/advanced/refresh`]: {
          status: 200,
          body: envelope(
            advancedValues({
              values: {
                envsns: { airTemp: propertyValue({ reported: 25.5 }) },
              },
            })
          ),
        },
      })
    )
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('22.46')

    await user.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(await screen.findByText('25.50')).toBeInTheDocument()
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          url === `/api${BASE}/advanced/refresh` && init?.method === 'POST'
      )
    ).toBe(true)
  })

  it('edits a number inline and PATCHes {value}, saving on Enter', async () => {
    const user = userEvent.setup()
    const patch = vi.fn((_: unknown) => ({
      status: 200,
      body: envelope(setPropertyResponse()),
    }))
    stubApi(
      routes({
        [`PATCH ${BASE}/advanced/properties/envsns/tempHigh`]: body =>
          patch(body),
      })
    )
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('tempHigh')

    await user.click(screen.getByRole('button', { name: 'Edit tempHigh' }))
    const input = screen.getByRole('textbox', { name: 'tempHigh' })
    expect(input).toHaveValue('30')
    await user.clear(input)
    await user.type(input, '35{Enter}')

    await waitFor(() => expect(patch).toHaveBeenCalledWith({ value: 35 }))
    await waitFor(() =>
      expect(
        screen.queryByRole('textbox', { name: 'tempHigh' })
      ).not.toBeInTheDocument()
    )
  })

  it('keeps the editor open when the gateway refuses the write', async () => {
    const user = userEvent.setup()
    stubApi(
      routes({
        [`PATCH ${BASE}/advanced/properties/envsns/ledOn`]: {
          status: 200,
          body: envelope(
            setPropertyResponse({
              status: 'invalid',
              message: 'not allowed now',
              propertyName: 'ledOn',
            })
          ),
        },
      })
    )
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('ledOn')

    await user.click(screen.getByRole('button', { name: 'Edit ledOn' }))
    await user.click(screen.getByRole('switch', { name: 'ledOn' }))
    await user.click(screen.getByRole('button', { name: 'Save ledOn' }))
    // Still editing: the refusal is not a success.
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: 'Save ledOn' })
      ).not.toHaveAttribute('data-loading')
    )
    expect(screen.getByRole('switch', { name: 'ledOn' })).toBeInTheDocument()

    await user.keyboard('{Escape}')
  })

  it("shows the gateway's own words when it refuses a value out of range", async () => {
    const user = userEvent.setup()
    stubApi(
      routes({
        [`PATCH ${BASE}/advanced/properties/envsns/tempHigh`]: {
          status: 400,
          body: {
            type: 'urn:problem-type:invalid-property-value',
            title: 'Invalid property value',
            status: 400,
            detail: 'tempHigh: must be between -40 and 85',
          },
        },
      })
    )
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('tempHigh')

    await user.click(screen.getByRole('button', { name: 'Edit tempHigh' }))
    const input = screen.getByRole('textbox', { name: 'tempHigh' })
    await user.clear(input)
    await user.type(input, '999{Enter}')
    expect(
      await screen.findAllByText('tempHigh: must be between -40 and 85')
    ).not.toHaveLength(0)
  })

  it('offline, offers edits only on persistent properties', async () => {
    stubApi(routes({}, false))
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('tempHigh')

    expect(screen.getByRole('button', { name: 'Edit tempHigh' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Edit ledOn' })).toBeDisabled()
    expect(screen.getByText(/Device offline/)).toBeInTheDocument()
  })

  it('force-reads a volatile property', async () => {
    const user = userEvent.setup()
    const forceRead = vi.fn((_: unknown) => ({
      status: 200,
      body: envelope({ mac: '00:1b:22:00:00:09', message: 'queued', queued: {} }),
    }))
    stubApi(routes({ [`POST ${BASE}/force-read`]: body => forceRead(body) }))
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('rawAdc')

    // Volatile values are dimmed; only they carry the refresh control.
    expect(
      screen.queryByRole('button', { name: 'Refresh airTemp' })
    ).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Refresh rawAdc' }))
    await waitFor(() =>
      expect(forceRead).toHaveBeenCalledWith({
        targets: { envsns: ['rawAdc'] },
      })
    )
  })

  it('dashes a value the node has not reported, one dash a cell', async () => {
    stubApi(
      routes({
        [`${BASE}/advanced/values`]: {
          status: 200,
          body: envelope(
            advancedValues({
              values: {
                envsns: { airTemp: propertyValue({ reported: null }) },
              },
            })
          ),
        },
      })
    )
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('airTemp')
    // Reported and the read-only property's Target.
    expect(
      within(row('airTemp')).getAllByRole('img', { name: 'No value' })
    ).toHaveLength(2)
  })

  it('collapses a feature set from its header', async () => {
    const user = userEvent.setup()
    stubApi(routes())
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    const header = await screen.findByRole('button', { expanded: true })
    await user.click(header)
    expect(header).toHaveAttribute('aria-expanded', 'false')
  })

  it('shows a learned set with its labels, units, enum labels and origin', async () => {
    stubApi({
      [`${BASE}/advanced/schema`]: {
        status: 200,
        body: envelope(learnedAdvancedSchema()),
      },
      [`${BASE}/advanced/values`]: {
        status: 200,
        body: envelope(
          advancedValues({
            values: {
              climate: {
                dew_point: propertyValue({ reported: 9.256 }),
                interval: propertyValue({
                  reported: 30,
                  isWritable: true,
                  isPersistent: true,
                }),
                fan: propertyValue({ reported: 1 }),
              },
            },
          })
        ),
      },
    })
    renderWithApp(<PropertiesContainer deviceId="N-9" />)

    expect(await screen.findByText('Dew point')).toBeInTheDocument()
    const header = screen.getByRole('button', { expanded: true })
    expect(header).toHaveTextContent('Climate')
    expect(header).toHaveTextContent('climate 0.2.0')
    expect(
      screen.getByText('Readings from the climate board')
    ).toBeInTheDocument()
    expect(within(row('Dew point')).getByText('9.3 °C')).toBeInTheDocument()
    expect(within(row('Dew point')).getByText('dew_point')).toBeInTheDocument()
    expect(within(row('Sample interval')).getByText('30 s')).toBeInTheDocument()
    expect(within(row('Fan')).getByText('On')).toBeInTheDocument()
  })

  it('finds a learned property by its label', async () => {
    const user = userEvent.setup()
    stubApi({
      [`${BASE}/advanced/schema`]: {
        status: 200,
        body: envelope(learnedAdvancedSchema()),
      },
      [`${BASE}/advanced/values`]: {
        status: 200,
        body: envelope(advancedValues({ values: {} })),
      },
    })
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    const search = await screen.findByRole('textbox', {
      name: 'Search properties',
    })
    await user.type(search, 'dew')
    expect(screen.getByText('Dew point')).toBeInTheDocument()
    expect(screen.queryByText('Fan')).not.toBeInTheDocument()
  })

  it('a viewer reads every value, with the reason and no write controls', async () => {
    signInAs('viewer')
    stubApi(routes())
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('rawAdc')

    expect(within(row('tempHigh')).getByText('30.00')).toBeInTheDocument()
    expect(
      screen.getByText(/Your role can't change these; they need the operator/)
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /^Edit / })
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /^Refresh/ })
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole('columnheader', { name: 'Edit' })
    ).not.toBeInTheDocument()
    expect(screen.getByRole('button', { expanded: true })).not.toHaveTextContent(
      'writable'
    )
  })

  it('an operator edits and force-reads', async () => {
    signInAs('operator')
    stubApi(routes())
    renderWithApp(<PropertiesContainer deviceId="N-9" />)
    await screen.findByText('rawAdc')

    expect(screen.getByRole('button', { name: 'Edit tempHigh' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Refresh rawAdc' })).toBeEnabled()
  })
})
