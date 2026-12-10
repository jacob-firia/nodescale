<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# DataTable

A paginated data table: TanStack Table with Mantine styling, server-side pagination and
sorting, row selection, a card view and a virtualized infinite scroll for phones, a
declarative filter system, and loading, error and empty states. `index.ts` is its public
surface; import from there.

## Files

- `ui/`: the table (`DataTable.tsx`, `DataTableHeader.tsx`, `DataTableBody.tsx`,
  `DataTablePagination.tsx`, `MantineDataTableWrapper.tsx`), the phone views
  (`DataTableMobile.tsx`, `DataTableMobileVirtual.tsx`, `DataTableCardGrid.tsx`) and the cards
  (`DataCard.tsx`, `DeviceListCard.tsx`, `RecordCard.tsx`, `MetricCell.tsx`).
- `ui/states/`: the loading, error, empty and stale states, each as a whole table and as a body.
- `ui/filters/`: the filter bar and panel (`DataTableFilters.tsx`, `DataTableFiltersMobile.tsx`,
  `DataTableFiltersCompactMobile.tsx`, `FilterPanel.tsx`) and, in `components/`, one component
  per filter type.
- `data/`: the hooks: pagination, row selection, filters and sort (`*.store.ts`, kept in the
  URL where a list should be linkable), filter counts and the table's query
  (`*.queries.ts`).
- `domain/`: the types, density constants and the pure rules for filter counts, filter
  validation and the table's helpers.
