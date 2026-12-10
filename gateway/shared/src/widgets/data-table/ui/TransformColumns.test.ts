// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * transformColumns — what a column's `size` and `fit` become in
 * mantine-datatable's column props. The layout these produce is checked in a
 * real browser by `DataTable.layout.browser.test.tsx`.
 */

import { describe, it, expect } from 'vitest'
import { transformColumns } from './TransformColumns'
import type { DataTableColumn } from '../domain/data-table.types'

type Row = { id: string; message: string; count: number }

const record: Row = { id: 'r1', message: 'Over threshold', count: 3 }

function one(column: DataTableColumn<Row>) {
  return transformColumns<Row>([column], false)[0]!
}

describe('transformColumns', () => {
  it('pins an unfitted column to its size, as before fit existed', () => {
    const col = one({ accessorKey: 'id', header: 'ID', size: 120 })

    expect(col.width).toBe(120)
    expect(col.titleStyle).toBeUndefined()
    expect(col.cellsStyle).toBeUndefined()
  })

  it('keeps an unfitted numeric column fixed and tabular', () => {
    const col = one({ accessorKey: 'count', size: 80, numeric: true })

    expect(col.width).toBe(80)
    expect(col.textAlign).toBe('right')
    expect(col.cellsStyle?.(record, 0)).toEqual({
      fontVariantNumeric: 'lining-nums tabular-nums',
    })
  })

  it('lets a content column grow from its size, on one line', () => {
    const col = one({ accessorKey: 'id', size: 110, fit: 'content' })

    expect(col.width).toBeUndefined()
    const style = { width: 1, minWidth: 110, whiteSpace: 'nowrap' }
    expect(col.titleStyle).toEqual(style)
    expect(col.cellsStyle?.(record, 0)).toEqual(style)
    // Its content is held at its own one-line width.
    const cell = col.render?.(record, 0) as { props: { style: object } }
    expect(cell.props.style).toEqual({ width: 'max-content' })
  })

  it('puts a fill column, header and cells, in a box that may shrink', () => {
    const col = one({
      accessorKey: 'message',
      header: 'Message',
      size: 300,
      fit: 'fill',
      truncate: true,
    })

    expect(col.width).toBeUndefined()
    const style = { overflow: 'hidden', whiteSpace: 'nowrap' }
    expect(col.titleStyle).toEqual(style)
    expect(col.cellsStyle?.(record, 0)).toEqual(style)
    // One grid track from nothing up to the content's one-line width.
    type Box = { props: { style: object; children: { props: object } } }
    const title = col.title as unknown as Box
    const cell = col.render?.(record, 0) as unknown as Box
    for (const box of [title, cell]) {
      expect(box.props.style).toEqual({
        display: 'grid',
        gridTemplateColumns: 'minmax(0, max-content)',
      })
    }
    expect(title.props.children.props).toMatchObject({ children: 'Message' })
  })
})
