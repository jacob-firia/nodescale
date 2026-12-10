// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'

import { Explainer, type ExplainerContent } from './ui/Explainer'

// `env="test"` disables Mantine's transitions and portals. The focus-trap test
// below depends on it: with transitions live, Mantine moves focus into the
// dropdown only after the enter transition settles, and jsdom never runs a
// transition — so focus arrives on a timer that starves under parallel load.
// That produced a test which passed alone and failed roughly one full run in
// three. Widening the `waitFor` would have hidden the timing rather than
// removing it.
function renderWithProvider(ui: React.ReactElement) {
  return render(<MantineProvider env="test">{ui}</MantineProvider>)
}

afterEach(cleanup)

const CONTENT: ExplainerContent = {
  title: 'Not confirmed on device',
  body: 'The device has not reported this value back.',
  causes: ['A poll was lost on the mesh.', 'The reply never arrived.'],
}

describe('Explainer', () => {
  it('names its trigger after what it explains', () => {
    renderWithProvider(<Explainer content={CONTENT} />)
    expect(
      screen.getByRole('button', { name: 'Explain: Not confirmed on device' })
    ).toBeVisible()
  })

  it('accepts an explicit trigger label', () => {
    renderWithProvider(<Explainer content={CONTENT} label="What is this?" />)
    expect(screen.getByRole('button', { name: 'What is this?' })).toBeVisible()
  })

  it('keeps the explanation closed until asked', () => {
    renderWithProvider(<Explainer content={CONTENT} />)
    expect(screen.queryByText(CONTENT.body)).not.toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /^Explain:/ })
    ).toHaveAttribute('aria-expanded', 'false')
  })

  it('shows the title, body and every cause on click', async () => {
    renderWithProvider(<Explainer content={CONTENT} />)
    await userEvent.click(screen.getByRole('button', { name: /^Explain:/ }))

    expect(await screen.findByText(CONTENT.body)).toBeInTheDocument()
    for (const cause of CONTENT.causes ?? []) {
      expect(screen.getByText(cause)).toBeInTheDocument()
    }
  })

  it('omits the causes section when there are none', async () => {
    renderWithProvider(
      <Explainer content={{ title: 'Confirmed', body: 'All good.' }} />
    )
    await userEvent.click(screen.getByRole('button', { name: /^Explain:/ }))

    expect(await screen.findByText('All good.')).toBeInTheDocument()
    expect(screen.queryByText('Any of these can cause it:')).not.toBeInTheDocument()
  })

  it('moves focus into the explanation so a keyboard reader lands on it', async () => {
    renderWithProvider(
      <Explainer
        content={{
          ...CONTENT,
          learnMoreHref: 'https://example.invalid/sync',
          learnMoreLabel: 'Read more about sync',
        }}
      />
    )
    await userEvent.click(screen.getByRole('button', { name: /^Explain:/ }))

    const link = await screen.findByRole('link', {
      name: 'Read more about sync',
    })
    // trapFocus: the first focusable node inside the dropdown takes focus, so
    // the explanation is reachable without a mouse.
    //
    // Still waited for rather than asserted outright — focus lands in an
    // effect, not synchronously with the click — but with transitions disabled
    // it settles immediately instead of racing a timer under load.
    await waitFor(() => expect(link).toHaveFocus())
  })

  // Closing is asserted through aria-expanded rather than the dropdown leaving
  // the DOM: Mantine unmounts it at the end of an exit transition, and jsdom
  // never runs transitions, so the node lingers regardless of state. What the
  // assertion is really for is the controlled-Popover wiring — an `opened` prop
  // without a matching `onChange` produces a popover that opens and never shuts.
  it('closes on Escape', async () => {
    renderWithProvider(<Explainer content={CONTENT} />)
    const trigger = screen.getByRole('button', { name: /^Explain:/ })

    await userEvent.click(trigger)
    expect(await screen.findByText(CONTENT.body)).toBeInTheDocument()
    expect(trigger).toHaveAttribute('aria-expanded', 'true')

    await userEvent.keyboard('{Escape}')

    expect(trigger).toHaveAttribute('aria-expanded', 'false')
  })

  it('toggles shut when the trigger is clicked again', async () => {
    renderWithProvider(<Explainer content={CONTENT} />)
    const trigger = screen.getByRole('button', { name: /^Explain:/ })

    await userEvent.click(trigger)
    expect(await screen.findByText(CONTENT.body)).toBeInTheDocument()

    await userEvent.click(trigger)
    expect(trigger).toHaveAttribute('aria-expanded', 'false')
  })
})
