// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { IconTag } from '@tabler/icons-react'
import { InfoCard } from './InfoCard'

afterEach(cleanup)

function iconOf(iconAccent?: boolean): SVGElement {
  const { container } = render(
    <MantineProvider env="test" theme={{ primaryColor: 'grape' }}>
      <InfoCard
        title="Tags"
        icon={IconTag}
        {...(iconAccent ? { iconAccent } : {})}
      />
    </MantineProvider>
  )
  return container.querySelector('svg')!
}

describe('InfoCard header icon', () => {
  it('is faded in the text colour by default', () => {
    const icon = iconOf()
    expect(icon.style.opacity).toBe('0.6')
    expect(icon.style.color).toBe('')
  })

  it('takes the theme primary colour at full strength when accented', () => {
    const icon = iconOf(true)
    expect(icon.style.opacity).toBe('')
    expect(icon.style.color).toBe('var(--mantine-color-grape-text)')
  })
})

describe('InfoCard title', () => {
  afterEach(cleanup)

  function headingOf(titleOrder?: 3): HTMLElement {
    const { getByRole } = render(
      <MantineProvider>
        <InfoCard title="Host" titleOrder={titleOrder} />
      </MantineProvider>
    )
    return getByRole('heading', { name: 'Host' })
  }

  it('is a level 4 heading by default', () => {
    expect(headingOf().tagName).toBe('H4')
  })

  it('takes the level it is given, to sit among a page’s top-level cards', () => {
    expect(headingOf(3).tagName).toBe('H3')
  })
})
