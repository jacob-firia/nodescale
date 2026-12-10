// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * `bodyFlush` is a styling claim, so it is measured in a real browser. The
 * padding moves off the card root and onto the header, which jsdom cannot
 * see: it does not apply stylesheets, so every box there reports zero.
 */
import { test, expect } from 'vitest'
import { render } from 'vitest-browser-react'
import { TestProviders } from '../../../shared/test-utils/browser-test-utils'
import { InfoCard } from './InfoCard'

const px = (value: string) => Number.parseFloat(value)

function boxes(container: Element) {
  const card = container.querySelector('.probe')!
  return {
    card: getComputedStyle(card),
    header: getComputedStyle(card.firstElementChild!),
  }
}

test('bodyFlush moves the padding from the card onto the header', async () => {
  const screen = await render(
    <InfoCard title="Site map" className="probe" bodyFlush>
      <div style={{ height: 40 }} />
    </InfoCard>,
    { wrapper: TestProviders }
  )
  const { card, header } = boxes(screen.container)

  // The card itself is unpadded, so a map or chart reaches its border.
  expect(px(card.paddingLeft)).toBe(0)
  expect(px(card.paddingRight)).toBe(0)
  expect(px(card.paddingBottom)).toBe(0)

  // The header puts the inset back for itself and carries the rule that
  // keeps the heading off the media below it.
  expect(px(header.paddingLeft)).toBeGreaterThan(0)
  expect(px(header.paddingRight)).toBeGreaterThan(0)
  expect(px(header.borderBottomWidth)).toBeGreaterThan(0)
})

test('without bodyFlush the card keeps its own padding and the header has no rule', async () => {
  const screen = await render(
    <InfoCard title="Site map" className="probe">
      <div style={{ height: 40 }} />
    </InfoCard>,
    { wrapper: TestProviders }
  )
  const { card, header } = boxes(screen.container)

  expect(px(card.paddingLeft)).toBeGreaterThan(0)
  expect(px(header.paddingLeft)).toBe(0)
  expect(px(header.borderBottomWidth)).toBe(0)
})
