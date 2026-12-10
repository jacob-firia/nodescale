// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable — an empty table on a phone page that scrolls the window.
 *
 * On a phone the page, not the table, scrolls, so the table flows into the
 * page. When it has nothing to list, its empty message belongs in the middle
 * of the space the page leaves below the toolbar, as on a desktop card, not
 * squeezed into a strip just under the toolbar.
 */

import { test, expect, beforeAll } from 'vitest'
import { page } from 'vitest/browser'
import { render } from 'vitest-browser-react'
import { TestProviders } from '../../../shared/test-utils/browser-test-utils'
import { WindowScrollProvider } from '../../../shared/contexts'
import { DataTable } from './DataTable'
import type { DataTableColumn } from '../domain/data-table.types'

type Row = { id: string; name: string }

const columns: DataTableColumn<Row>[] = [
  { accessorKey: 'id', header: 'ID' },
  { accessorKey: 'name', header: 'Name' },
]
const noop = () => {}

beforeAll(async () => {
  await page.viewport(375, 812)
})

test('on a phone page, an empty table fills the space below its toolbar and centres its message', async () => {
  const screen = await render(
    <WindowScrollProvider value>
      {/* The window-scroll page: a column at least a screen tall whose content grows. */}
      <div
        data-testid="page"
        style={{ display: 'flex', flexDirection: 'column', minHeight: 700 }}
      >
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
          <DataTable<Row>
            data={[]}
            columns={columns}
            getRowId={row => row.id}
            emptyTitle="Nothing to list"
            pagination={{ page: 1, pageSize: 25, totalItems: 0, totalPages: 0 }}
            onPageChange={noop}
            onPageSizeChange={noop}
          />
        </div>
      </div>
    </WindowScrollProvider>,
    { wrapper: TestProviders }
  )
  const title = screen.getByText('Nothing to list')
  await expect.element(title).toBeVisible()

  const pageBox = screen.getByTestId('page').element().getBoundingClientRect()
  const titleBox = title.element().getBoundingClientRect()
  // The message sits in the lower half of a 700px page, not in a 200px strip
  // at the top of it.
  expect(titleBox.top - pageBox.top).toBeGreaterThan(pageBox.height / 3)
  expect(pageBox.height).toBeLessThan(720)
})
