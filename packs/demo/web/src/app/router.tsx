// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import {
  createBrowserRouter,
  RouterProvider,
  type RouteObject,
} from 'react-router-dom'
import { buildConsoleRoutes } from '@iot/web-platform/console'
import { getModuleRoutes } from '@iot/web-platform/shared/ui/module-page-slots'
import { demoConsole } from './console'

// The design system page, in development only: outside the sign-in guard and the settings
// bootstrap, so it needs no gateway. The constant condition drops it, and its chunk, from the
// production build.
const PUBLIC_ROUTES: RouteObject[] = import.meta.env.DEV
  ? [
      {
        path: '/design-system',
        lazy: async () => ({ Component: (await import('./dev/design-system.page')).DesignSystemPage }),
      },
    ]
  : []

/**
 * The app's route table: the console's, with the composed packs' pages
 * (`WebPack.routes`) inside the signed-in shell.
 */
export function buildRoutes(
  moduleRoutes: readonly RouteObject[] = []
): RouteObject[] {
  return buildConsoleRoutes(demoConsole, {
    publicRoutes: PUBLIC_ROUTES,
    moduleRoutes,
  })
}

/** The app's own screens, with no module page: what the route tests mount. */
export const appRoutes = buildRoutes()

// Built once, on first render rather than at module load, so the packs'
// routes are registered before the table is read.
let router: ReturnType<typeof createBrowserRouter> | null = null

function appRouter(): ReturnType<typeof createBrowserRouter> {
  if (router) return router
  router = createBrowserRouter(buildRoutes(getModuleRoutes()))
  return router
}

export function AppRouter(): ReactElement {
  return <RouterProvider router={appRouter()} />
}
