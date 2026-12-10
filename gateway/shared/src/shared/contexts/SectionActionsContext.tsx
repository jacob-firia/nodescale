// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SectionActionsContext
 *
 * Context for child pages to lift action buttons to the section header.
 * This enables pages to show their actions in the section header without prop drilling.
 *
 * @example
 * // In child page:
 * useSectionActions(
 *   <Button onClick={handleClick}>New Item</Button>
 * )
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  useMemo,
  type ReactNode,
} from 'react'

interface SectionActionsContextValue {
  /** Current actions to render in section header */
  actions: ReactNode
  /** Set actions (called by child pages) */
  setActions: (actions: ReactNode) => void
  /** Clear actions (called on unmount) */
  clearActions: () => void
}

const SectionActionsContext = createContext<SectionActionsContextValue | null>(
  null
)

interface SectionActionsProviderProps {
  children: ReactNode
}

/**
 * Provider that wraps section content to enable action lifting.
 * Used internally by SectionLayout.
 */
export function SectionActionsProvider({
  children,
}: SectionActionsProviderProps): React.ReactElement {
  const [actions, setActionsState] = useState<ReactNode>(null)

  const setActions = useCallback((newActions: ReactNode) => {
    setActionsState(newActions)
  }, [])

  const clearActions = useCallback(() => {
    setActionsState(null)
  }, [])

  const value = useMemo(
    () => ({ actions, setActions, clearActions }),
    [actions, setActions, clearActions]
  )

  return (
    <SectionActionsContext.Provider value={value}>
      {children}
    </SectionActionsContext.Provider>
  )
}

/**
 * Hook to access the section actions context.
 * Returns null if used outside of SectionActionsProvider.
 */
export function useSectionActionsContext(): SectionActionsContextValue | null {
  return useContext(SectionActionsContext)
}
