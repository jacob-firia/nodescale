// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * transformColumns — the tablet forms of a column.
 *
 * A tablet's table is narrower than a desktop's, so a column may draw a
 * shorter cell there, and a name or message may wrap rather than be cut.
 */

import { describe, expect, it } from 'vitest'
import { isValidElement, type CSSProperties, type ReactElement } from 'react'
import { transformColumns } from './TransformColumns'
import type { DataTableColumn } from '../domain/data-table.types'

type Row = { id: string; when: string; note: string }
const row: Row = { id: '1', when: 'long form', note: 'a long message' }

const columns: DataTableColumn<Row>[] = [
  {
    accessorKey: 'when',
    header: 'Time',
    size: 180,
    fit: 'content',
    cell: ({ getValue }) => `${getValue() as string}`,
    tabletCell: () => 'short form',
  },
  {
    accessorKey: 'note',
    header: 'Message',
    fit: 'fill',
    truncate: true,
    tabletWrap: true,
  },
]

function text(node: unknown): string {
  if (typeof node === 'string') return node
  if (isValidElement(node)) {
    const children = (node.props as { children?: unknown }).children
    return Array.isArray(children)
      ? children.map(text).join('')
      : text(children)
  }
  return ''
}

describe('transformColumns on a tablet', () => {
  it('draws the shorter cell, and drops the desktop least width', () => {
    const [time] = transformColumns(columns, true)
    expect(text(time!.render!(row, 0))).toBe('short form')
    expect(time!.titleStyle).toMatchObject({ minWidth: undefined })
  })

  it('wraps a column that asks to, rather than cutting it', () => {
    const [, note] = transformColumns(columns, true)
    expect(note!.titleStyle).toEqual({ whiteSpace: 'normal' })
    expect(text(note!.title)).toBe('Message')
  })

  it("breaks a wrapping column's header at every space, so the cells set its width", () => {
    const [, note] = transformColumns(columns, true)
    expect(isValidElement(note!.title)).toBe(true)
    const style = (note!.title as ReactElement<{ style: CSSProperties }>).props
      .style
    expect(style).toMatchObject({ width: 'min-content' })
  })

  it("sets a wrapped header's lines close, so its two lines read as one label", () => {
    const [, note] = transformColumns(columns, true)
    const style = (note!.title as ReactElement<{ style: CSSProperties }>).props
      .style
    expect(style).toMatchObject({ lineHeight: 1.2 })
  })

  it('leaves the desktop table as it was', () => {
    const [time, note] = transformColumns(columns, false)
    expect(text(time!.render!(row, 0))).toBe('long form')
    expect(time!.titleStyle).toMatchObject({ minWidth: 180 })
    expect(note!.titleStyle).toMatchObject({ whiteSpace: 'nowrap' })
  })
})

describe('transformColumns on a narrow desktop table', () => {
  it('wraps a column that asks to, under its one-line header', () => {
    const [time, note] = transformColumns(columns, false, true)
    expect(note!.titleStyle).toEqual({ whiteSpace: 'normal' })
    expect(note!.title).toBe('Message')
    expect(text(time!.render!(row, 0))).toBe('long form')
  })
})
