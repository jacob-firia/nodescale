// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, afterEach } from 'vitest'
import { cleanup, renderWithProviders, screen } from '../test-utils/render'

import { linkifyNote } from './linkify-note'

afterEach(cleanup)

function renderNote(text: string) {
  return renderWithProviders(<>{linkifyNote(text)}</>)
}

describe('linkifyNote', () => {
  describe('phone numbers', () => {
    it.each([
      '(806) 555-0142',
      '806-555-0142',
      '806.555.0142',
      '+1 806-555-0142',
    ])('links %s however it was typed', text => {
      renderNote(`Call ${text} when you get there`)

      const link = screen.getByRole('link')
      expect(link).toHaveAttribute('href', expect.stringMatching(/^tel:/))
    })

    it('strips punctuation out of the dialled number but not the label', () => {
      renderNote('Sam: (806) 555-0142')

      const link = screen.getByRole('link')
      expect(link).toHaveAttribute('href', 'tel:8065550142')
      expect(link).toHaveTextContent('(806) 555-0142')
    })

    it('leaves a part number alone', () => {
      // An over-eager pattern would turn stock codes into phone links, and a
      // wrong link is a wrong call placed from a field.
      renderNote('Replaced bracket P/N 4482 and torqued to 55')

      expect(screen.queryByRole('link')).not.toBeInTheDocument()
    })
  })

  describe('urls', () => {
    it('links an http url', () => {
      renderNote('Procedure at https://wiki.example.com/procedure')

      expect(screen.getByRole('link')).toHaveAttribute(
        'href',
        'https://wiki.example.com/procedure'
      )
    })

    it('gives a bare www link a scheme', () => {
      renderNote('See www.example.com for the manual')

      expect(screen.getByRole('link')).toHaveAttribute(
        'href',
        'https://www.example.com'
      )
    })

    it('opens external links safely', () => {
      renderNote('https://example.com')

      const link = screen.getByRole('link')
      expect(link).toHaveAttribute('target', '_blank')
      expect(link).toHaveAttribute('rel', expect.stringContaining('noopener'))
    })

    it('leaves sentence punctuation out of the href', () => {
      renderNote('Procedure is at https://wiki.example.com/procedure.')

      expect(screen.getByRole('link')).toHaveAttribute(
        'href',
        'https://wiki.example.com/procedure'
      )
    })
  })

  describe('plain text', () => {
    it('renders a note with nothing to link unchanged', () => {
      renderNote('North door sensor intermittent; check before each shift')

      expect(
        screen.getByText(/North door sensor intermittent/)
      ).toBeInTheDocument()
      expect(screen.queryByRole('link')).not.toBeInTheDocument()
    })

    it('handles an empty note', () => {
      expect(() => renderNote('')).not.toThrow()
    })

    it('does not render note text as markup', () => {
      // Operator-authored text is data. This is why linkify returns nodes
      // rather than an HTML string.
      renderNote('<img src=x onerror=alert(1)>')

      expect(document.querySelector('img')).toBeNull()
      expect(screen.getByText(/<img src=x/)).toBeInTheDocument()
    })
  })

  describe('several in one note', () => {
    it('links each of them', () => {
      renderNote(
        'Sam (806) 555-0142, procedure https://wiki.example.com/procedure'
      )

      expect(screen.getAllByRole('link')).toHaveLength(2)
    })
  })
})
