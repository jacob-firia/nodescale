// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Column Transformer Utility
 *
 * Transforms our DataTable column definitions to mantine-datatable format.
 */

import { createElement, type CSSProperties, type ReactNode } from 'react'
import { Text, Tooltip } from '@mantine/core'
import type { DataTableColumn as OurColumn } from '../domain/data-table.types'
import type { DataTableColumn as MantineColumn } from 'mantine-datatable'

/**
 * Check if column should be visible based on priority and viewport.
 */
function shouldShowColumn<T>(
  columnDef: OurColumn<T>,
  isTablet: boolean
): boolean {
  const priority = 'priority' in columnDef ? columnDef.priority : 'essential'
  if (!isTablet) return true
  return priority === 'essential' || priority === 'high'
}

/**
 * Check if column is numeric.
 */
function isNumericColumn<T>(columnDef: OurColumn<T>): boolean {
  return 'numeric' in columnDef && columnDef.numeric === true
}

/**
 * Check if column has nullDisplay configured.
 */
function hasNullDisplay<T>(columnDef: OurColumn<T>): boolean {
  return 'nullDisplay' in columnDef && columnDef.nullDisplay === 'dash'
}

/**
 * Check if column has truncate enabled.
 */
function isTruncateColumn<T>(columnDef: OurColumn<T>): boolean {
  return 'truncate' in columnDef && columnDef.truncate === true
}

/**
 * Create a styled em dash element for null/undefined values.
 */
function renderNullDash() {
  // Cast needed: Mantine polymorphic component types don't align with createElement overloads
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return createElement(Text as any, { c: 'dimmed', opacity: 0.6 }, '\u2014')
}

/**
 * Wrap text content in a Tooltip + truncated Text.
 */
function wrapTruncated(text: string) {
  // Cast needed: Mantine polymorphic component types don't align with createElement overloads
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return createElement(
    Tooltip as any,
    { label: text, multiline: true, maw: 300, openDelay: 400 },
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    createElement(Text as any, { size: 'sm', truncate: 'end' }, text)
  )
}

/**
 * The header and cell style that sizes a fitted column (see `fit` on the
 * column type). The table is laid out to its container, so:
 * - a 'content' column asks for 1px and gets the least its content allows
 *   on one line, never under `size`;
 * - a 'fill' column's content sits in a `fillBox`, which is what lets it
 *   shrink; the cell itself only clips.
 */
function columnFitStyle(
  fit: 'content' | 'fill' | undefined,
  size: number | undefined
): CSSProperties | undefined {
  if (fit === 'content') {
    return { width: 1, minWidth: size, whiteSpace: 'nowrap' }
  }
  if (fit === 'fill') {
    return { overflow: 'hidden', whiteSpace: 'nowrap' }
  }
  return undefined
}

/**
 * Holds a 'fill' column's header or cell content. The table lays its columns
 * out from what their content asks for: at most its one-line width, at least
 * nothing. A one-track grid of `minmax(0, max-content)` answers exactly that,
 * so the table shares the room left over among the fill columns by how much
 * text each one has, and when the room runs short each one shrinks, its text
 * ending in an ellipsis, instead of widening the table.
 *
 * (A max-width of 0 on the cell gets the shrinking but hides the text width
 * too, so the table splits the room evenly: a short device name got as much
 * as a long message.)
 */
function fillBox(content: ReactNode) {
  return createElement(
    'div',
    {
      style: { display: 'grid', gridTemplateColumns: 'minmax(0, max-content)' },
    },
    createElement(
      'div',
      {
        style: {
          minWidth: 0,
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
        },
      },
      content
    )
  )
}

/**
 * A wrapping column's header, broken at every space ("Device" over "Name"), so
 * the column is as wide as its cells and not as its title. Its lines sit at
 * 1.2 of the font size, closer than body text, so a two-line header reads as
 * one label and the header band stays as low as a one-line row allows.
 */
function wrapBox(header: string) {
  return createElement(
    'span',
    {
      style: {
        display: 'inline-block',
        width: 'min-content',
        whiteSpace: 'normal',
        lineHeight: 1.2,
      },
    },
    header
  )
}

/**
 * Transform our column definitions to mantine-datatable format.
 */
export function transformColumns<T extends Record<string, unknown>>(
  columns: OurColumn<T>[],
  isTablet: boolean,
  narrow = false
): MantineColumn<T>[] {
  return columns
    .filter(col => shouldShowColumn(col, isTablet))
    .map(col => {
      const accessor = 'accessorKey' in col ? col.accessorKey : col.id
      const isNumeric = isNumericColumn(col)

      // A column that wraps on a tablet takes its share of the width and
      // breaks its text onto lines there, so it neither clips nor truncates.
      // A narrow desktop table (a detail panel beside it) wraps the same
      // columns, keeping its one-line headers.
      const wraps = (isTablet || narrow) && col.tabletWrap === true
      const fit = 'fit' in col && !wraps ? col.fit : undefined
      // A tablet's shorter cell is narrower than the desktop's, so the
      // desktop's least width does not hold there.
      const tabletCell = isTablet ? col.tabletCell : undefined
      const fitStyle = wraps
        ? ({ whiteSpace: 'normal' } as CSSProperties)
        : columnFitStyle(fit, tabletCell ? undefined : col.size)

      const mantineCol: MantineColumn<T> = {
        accessor: accessor as keyof T,
        sortable: col.enableSorting !== false,
        ...(typeof col.header === 'string' && {
          title: wraps
            ? isTablet
              ? wrapBox(col.header)
              : col.header
            : fit === 'fill'
              ? fillBox(col.header)
              : col.header,
        }),
        // mantine-datatable pins `width` as width, min-width and max-width
        // alike, so only an unfitted column hands `size` over as `width`.
        ...(col.size != null && fit == null && !wraps && { width: col.size }),
        ...(fitStyle && { titleStyle: fitStyle }),
        ...((isNumeric || fitStyle) && {
          cellsStyle: () => ({
            ...fitStyle,
            ...(isNumeric && {
              fontVariantNumeric: 'lining-nums tabular-nums',
            }),
          }),
        }),
        ...(isNumeric && { textAlign: 'right' as const }),
      }

      const nullCheck = hasNullDisplay(col)

      if (tabletCell) {
        mantineCol.render = (record: T) => {
          if (nullCheck && record[accessor as keyof T] == null) {
            return renderNullDash()
          }
          return tabletCell(record)
        }
      } else if (col.cell && nullCheck) {
        // Custom cell renderer with null display: check raw value first
        mantineCol.render = (record: T) => {
          const value = record[accessor as keyof T]
          if (value == null) return renderNullDash()
          return col.cell!({
            row: { original: record },
            getValue: () => value,
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
          } as any)
        }
      } else if (col.cell) {
        // Custom cell renderer without null display
        mantineCol.render = (record: T) =>
          col.cell!({
            row: { original: record },
            getValue: () => record[accessor as keyof T],
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
          } as any)
      } else if (nullCheck) {
        // No custom renderer but nullDisplay is set: check raw accessor value
        mantineCol.render = (record: T) => {
          const value = record[accessor as keyof T]
          if (value == null) return renderNullDash()
          return value as ReactNode
        }
      }

      // Truncation wrapping: wrap string/number output in Tooltip + truncated Text
      if (isTruncateColumn(col) && !wraps) {
        const innerRender = mantineCol.render
        if (innerRender) {
          const wrappedRender = innerRender
          mantineCol.render = (record: T, index: number) => {
            const content = wrappedRender(record, index)
            if (typeof content === 'string' || typeof content === 'number') {
              return wrapTruncated(String(content))
            }
            return content
          }
        } else {
          // No custom render — wrap the raw accessor value
          mantineCol.render = (record: T) => {
            const value = record[accessor as keyof T]
            if (value == null) return value as ReactNode
            if (typeof value === 'string' || typeof value === 'number') {
              return wrapTruncated(String(value))
            }
            return value as ReactNode
          }
        }
      }

      // A content-fitted column must never cut what it holds. A Mantine Badge
      // ellipsizes its label when squeezed, so in a table laid out to the
      // container its cell would shrink below the badge. Holding the content
      // at its one-line width makes that width the column's minimum.
      if (fit === 'content') {
        const fitInner = mantineCol.render
        mantineCol.render = (record: T, index: number) =>
          createElement(
            'div',
            { style: { width: 'max-content' } },
            fitInner
              ? fitInner(record, index)
              : (record[accessor as keyof T] as ReactNode)
          )
      }

      if (fit === 'fill') {
        const fillInner = mantineCol.render
        mantineCol.render = (record: T, index: number) =>
          fillBox(
            fillInner
              ? fillInner(record, index)
              : (record[accessor as keyof T] as ReactNode)
          )
      }

      // Numeric columns with custom renderers: wrap output in a right-aligned
      // flex container. textAlign:'right' only affects inline content, but
      // components like <Group> or <Text> render as block-level and ignore it.
      if (isNumeric && mantineCol.render) {
        const numericInner = mantineCol.render
        mantineCol.render = (record: T, index: number) => {
          const content = numericInner(record, index)
          return createElement(
            'div',
            {
              style: {
                display: 'flex',
                justifyContent: 'flex-end',
                alignItems: 'center',
              },
            },
            content
          )
        }
      }

      return mantineCol
    })
}
