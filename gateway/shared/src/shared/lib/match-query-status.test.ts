// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import type { QueryLike } from './match-query-status'
import {
  combineQueryStatus,
  isQueryEmpty,
  matchQueryStatus,
} from './match-query-status'

// ── isQueryEmpty ────────────────────────────────────────────────────────────

describe('isQueryEmpty', () => {
  it('null → empty', () => {
    expect(isQueryEmpty(null)).toBe(true)
  })

  it('undefined → empty', () => {
    expect(isQueryEmpty(undefined)).toBe(true)
  })

  it('[] → empty', () => {
    expect(isQueryEmpty([])).toBe(true)
  })

  it('{ items: [] } → empty (paginated envelope)', () => {
    expect(isQueryEmpty({ items: [] })).toBe(true)
  })

  it('{ items: [], totalCount: 0 } → empty (envelope with metadata)', () => {
    expect(isQueryEmpty({ items: [], totalCount: 0 })).toBe(true)
  })

  it('[1, 2, 3] → not empty', () => {
    expect(isQueryEmpty([1, 2, 3])).toBe(false)
  })

  it('{ items: [1] } → not empty', () => {
    expect(isQueryEmpty({ items: [1] })).toBe(false)
  })

  it('"hello" → not empty', () => {
    expect(isQueryEmpty('hello')).toBe(false)
  })

  it('"" → not empty (string, not null)', () => {
    expect(isQueryEmpty('')).toBe(false)
  })

  it('0 → not empty', () => {
    expect(isQueryEmpty(0)).toBe(false)
  })

  it('false → not empty', () => {
    expect(isQueryEmpty(false)).toBe(false)
  })

  it('{} → not empty (plain object without items)', () => {
    expect(isQueryEmpty({})).toBe(false)
  })

  it('{ items: "not-array" } → not empty', () => {
    expect(isQueryEmpty({ items: 'not-array' })).toBe(false)
  })
})

// ── matchQueryStatus (3-state) ──────────────────────────────────────────────

describe('matchQueryStatus (3-state)', () => {
  it('pending → calls pending handler', () => {
    const query = {
      status: 'pending' as const,
      data: undefined,
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      success: () => 'SUCCESS',
    })
    expect(result).toBe('PENDING')
  })

  it('error → calls error handler with error value', () => {
    const err = new Error('boom')
    const query = {
      status: 'error' as const,
      data: undefined,
      error: err,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: e => `ERROR: ${e.message}`,
      success: () => 'SUCCESS',
    })
    expect(result).toBe('ERROR: boom')
  })

  it('success → calls success handler with data', () => {
    const query = {
      status: 'success' as const,
      data: [1, 2, 3],
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      success: data => `GOT ${data.length}`,
    })
    expect(result).toBe('GOT 3')
  })

  it('success with empty array → still calls success (no empty handler)', () => {
    const query = {
      status: 'success' as const,
      data: [] as number[],
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      success: data => `GOT ${data.length}`,
    })
    expect(result).toBe('GOT 0')
  })
})

// ── matchQueryStatus (4-state) ──────────────────────────────────────────────

describe('matchQueryStatus (4-state)', () => {
  it('pending → calls pending handler', () => {
    const query = {
      status: 'pending' as const,
      data: undefined,
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      empty: () => 'EMPTY',
      success: () => 'SUCCESS',
    })
    expect(result).toBe('PENDING')
  })

  it('error → calls error handler', () => {
    const err = new Error('fail')
    const query = {
      status: 'error' as const,
      data: undefined,
      error: err,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: e => `ERROR: ${e.message}`,
      empty: () => 'EMPTY',
      success: () => 'SUCCESS',
    })
    expect(result).toBe('ERROR: fail')
  })

  it('success with empty array → calls empty handler', () => {
    const query = {
      status: 'success' as const,
      data: [] as number[],
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      empty: () => 'EMPTY',
      success: () => 'SUCCESS',
    })
    expect(result).toBe('EMPTY')
  })

  it('success with null data → calls empty handler', () => {
    const query = {
      status: 'success' as const,
      data: null,
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      empty: () => 'EMPTY',
      success: () => 'SUCCESS',
    })
    expect(result).toBe('EMPTY')
  })

  it('success with { items: [] } → calls empty handler', () => {
    const query = {
      status: 'success' as const,
      data: { items: [] as number[] },
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      empty: () => 'EMPTY',
      success: () => 'SUCCESS',
    })
    expect(result).toBe('EMPTY')
  })

  it('success with data → calls success handler', () => {
    const query = {
      status: 'success' as const,
      data: [1, 2],
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      empty: () => 'EMPTY',
      success: data => `GOT ${data.length}`,
    })
    expect(result).toBe('GOT 2')
  })

  it('success with { items: [1] } → calls success handler', () => {
    const query = {
      status: 'success' as const,
      data: { items: [1] },
      error: null,
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      empty: () => 'EMPTY',
      success: data => `GOT ${data.items.length}`,
    })
    expect(result).toBe('GOT 1')
  })
})

// ── matchQueryStatus — isFetching-driven routing ────────────────────────────

describe('matchQueryStatus — isFetching-driven routing', () => {
  // 3-state handlers used for all cases here unless noted
  const h3 = {
    pending: () => 'PENDING',
    error: (e: Error) => `ERROR: ${e.message}`,
    success: (data: unknown) => `SUCCESS: ${JSON.stringify(data)}`,
  }

  it('error + no data + isFetching:true → pending() (cold-start recovery in flight)', () => {
    const query = {
      status: 'error' as const,
      data: undefined,
      error: new Error('transient'),
      isFetching: true,
    }
    expect(matchQueryStatus(query, h3)).toBe('PENDING')
  })

  it('error + no data + isFetching:false → error() (settled, unrecoverable)', () => {
    const err = new Error('permanent')
    const query = {
      status: 'error' as const,
      data: undefined,
      error: err,
      isFetching: false,
    }
    expect(matchQueryStatus(query, h3)).toBe('ERROR: permanent')
  })

  it('error + data present + isFetching:false → success(data) (failed poll, settled, has cached data)', () => {
    const query = {
      status: 'error' as const,
      data: [42, 43],
      error: new Error('poll fail'),
      isFetching: false,
    }
    expect(matchQueryStatus(query, h3)).toBe('SUCCESS: [42,43]')
  })

  it('error + data present + isFetching:true → success(data) (failed poll, refetch in flight)', () => {
    const query = {
      status: 'error' as const,
      data: ['a', 'b'],
      error: new Error('poll fail'),
      isFetching: true,
    }
    expect(matchQueryStatus(query, h3)).toBe('SUCCESS: ["a","b"]')
  })

  it('error + empty array data + isFetching:false → empty() with 4-state handlers', () => {
    const query = {
      status: 'error' as const,
      data: [] as number[],
      error: new Error('poll fail'),
      isFetching: false,
    }
    const result = matchQueryStatus(query, {
      pending: () => 'PENDING',
      error: () => 'ERROR',
      empty: () => 'EMPTY',
      success: () => 'SUCCESS',
    })
    expect(result).toBe('EMPTY')
  })

  it('pending + data present (placeholder) + isFetching:true → pending() (pending takes precedence)', () => {
    const query = {
      status: 'pending' as const,
      data: [1, 2, 3], // placeholder data present
      error: null,
      isFetching: true,
    }
    expect(matchQueryStatus(query, h3)).toBe('PENDING')
  })
})

// ── combineQueryStatus ──────────────────────────────────────────────────────

describe('combineQueryStatus', () => {
  // Helpers to build QueryLike literals concisely
  function pending<T = undefined>(): QueryLike<T, Error> {
    return { status: 'pending', data: undefined, error: null, isFetching: true }
  }

  function success<T>(data: T, isFetching = false): QueryLike<T, Error> {
    return { status: 'success', data, error: null, isFetching }
  }

  function errored<T = undefined>(
    opts: { data?: T; isFetching?: boolean; error?: Error } = {}
  ): QueryLike<T, Error> {
    return {
      status: 'error',
      data: opts.data,
      error: opts.error ?? new Error('boom'),
      isFetching: opts.isFetching ?? false,
    }
  }

  // ── status combination ──────────────────────────────────────────────────

  it('all pending → combined status is pending', () => {
    const combined = combineQueryStatus(pending(), pending())
    expect(combined.status).toBe('pending')
  })

  it('one pending + rest success → combined status is pending', () => {
    const combined = combineQueryStatus(pending(), success(42))
    expect(combined.status).toBe('pending')
  })

  it('pending takes precedence over error', () => {
    const combined = combineQueryStatus(pending(), errored())
    expect(combined.status).toBe('pending')
  })

  it('one errored + rest success (no pending) → combined status is error', () => {
    const combined = combineQueryStatus(errored(), success(42))
    expect(combined.status).toBe('error')
  })

  it('all success → combined status is success', () => {
    const combined = combineQueryStatus(success(1), success(2))
    expect(combined.status).toBe('success')
  })

  // ── data combination ────────────────────────────────────────────────────

  it('all inputs have data → combined data is the tuple', () => {
    const combined = combineQueryStatus(
      success(1),
      success('hello'),
      success([true])
    )
    expect(combined.data).toEqual([1, 'hello', [true]])
  })

  it('any input missing data → combined data is undefined', () => {
    const combined = combineQueryStatus(success(1), pending<string>())
    expect(combined.data).toBeUndefined()
  })

  it('errored input WITH data → allHaveData=true, combined data is full tuple', () => {
    // Background poll failed but cache is still populated.
    const combined = combineQueryStatus(errored({ data: 99 }), success(42))
    expect(combined.data).toEqual([99, 42])
    expect(combined.status).toBe('error')
  })

  it('errored input WITHOUT data → combined data is undefined', () => {
    const combined = combineQueryStatus(
      errored({ data: undefined }),
      success(42)
    )
    expect(combined.data).toBeUndefined()
  })

  // ── error field ─────────────────────────────────────────────────────────

  it("combined error is the first errored input's error", () => {
    const err1 = new Error('first')
    const err2 = new Error('second')
    const combined = combineQueryStatus(
      errored({ error: err1 }),
      errored({ error: err2 })
    )
    expect(combined.error).toBe(err1)
  })

  it('combined error is null when no inputs are errored', () => {
    const combined = combineQueryStatus(success(1), success(2))
    expect(combined.error).toBeNull()
  })

  // ── isFetching combination ──────────────────────────────────────────────

  it('combined isFetching is true if any input is fetching', () => {
    const combined = combineQueryStatus(
      errored({ isFetching: true }),
      success(42, false)
    )
    expect(combined.isFetching).toBe(true)
  })

  it('combined isFetching is false when no input is fetching', () => {
    const combined = combineQueryStatus(
      errored({ isFetching: false }),
      success(42, false)
    )
    expect(combined.isFetching).toBe(false)
  })

  it('combined isFetching is true when a success input is fetching (background refetch)', () => {
    const combined = combineQueryStatus(success(1, true), success(2, false))
    expect(combined.isFetching).toBe(true)
  })

  // ── error-with-fetching correctness (key scenario) ──────────────────────

  it('one errored (no data, isFetching:true) + rest success → correct shape for pending() routing', () => {
    // This is the cold-start recovery scenario. When fed into matchQueryStatus, it
    // should route to pending() because status=error, data=undefined, isFetching=true.
    const combined = combineQueryStatus(
      errored({ data: undefined, isFetching: true }),
      success(42)
    )
    expect(combined.status).toBe('error')
    expect(combined.data).toBeUndefined()
    expect(combined.isFetching).toBe(true)
  })

  it('one errored (no data, isFetching:false) + rest success → correct shape for error() routing', () => {
    const combined = combineQueryStatus(
      errored({ data: undefined, isFetching: false }),
      success(42)
    )
    expect(combined.status).toBe('error')
    expect(combined.data).toBeUndefined()
    expect(combined.isFetching).toBe(false)
  })
})

// ── combineQueryStatus → matchQueryStatus integration ───────────────────────

describe('combineQueryStatus → matchQueryStatus integration', () => {
  const handlers = {
    pending: () => 'PENDING' as const,
    error: (_e: unknown) => 'ERROR' as const,
    success: (_d: unknown) => 'SUCCESS' as const,
  }

  it('all success → success handler fires', () => {
    const result = matchQueryStatus(
      combineQueryStatus(
        { status: 'success', data: 1, error: null, isFetching: false },
        { status: 'success', data: 2, error: null, isFetching: false }
      ),
      handlers
    )
    expect(result).toBe('SUCCESS')
  })

  it('one errored (no data, fetching) → pending handler fires (skeleton, not error box)', () => {
    const result = matchQueryStatus(
      combineQueryStatus(
        {
          status: 'error',
          data: undefined,
          error: new Error('net'),
          isFetching: true,
        },
        { status: 'success', data: 2, error: null, isFetching: false }
      ),
      handlers
    )
    expect(result).toBe('PENDING')
  })

  it('one errored (no data, settled) → error handler fires', () => {
    const result = matchQueryStatus(
      combineQueryStatus(
        {
          status: 'error',
          data: undefined,
          error: new Error('perm'),
          isFetching: false,
        },
        { status: 'success', data: 2, error: null, isFetching: false }
      ),
      handlers
    )
    expect(result).toBe('ERROR')
  })

  it('one errored with data, one success → success handler fires (last-good data shown)', () => {
    const result = matchQueryStatus(
      combineQueryStatus(
        {
          status: 'error',
          data: 99,
          error: new Error('poll'),
          isFetching: false,
        },
        { status: 'success', data: 2, error: null, isFetching: false }
      ),
      handlers
    )
    expect(result).toBe('SUCCESS')
  })

  it('success handler receives the data tuple', () => {
    const result = matchQueryStatus(
      combineQueryStatus(
        { status: 'success', data: 'hello', error: null, isFetching: false },
        { status: 'success', data: 42, error: null, isFetching: false }
      ),
      {
        pending: () => null,
        error: () => null,
        success: ([a, b]) => `${a}-${b}`,
      }
    )
    expect(result).toBe('hello-42')
  })
})
