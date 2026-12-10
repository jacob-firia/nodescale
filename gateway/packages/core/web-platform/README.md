<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# @iot/web-platform

The core-owned, **product-neutral web platform** surface. It is the generic base
every gateway web shell builds on — a product's shell with its packs, and the
reference application's shell (`packs/demo/web`, no pack): the
device-kind contract + registry a pack declares against, so core consumes device
kinds generically and packs populate them.

## The registry core

This is a pnpm workspace package — it is in `pnpm-workspace.yaml`, has a
`package.json` / `tsconfig.json` / `vitest.config.ts`, and participates in the
root `pnpm typecheck` and `pnpm test` (Turbo). It carries the device-registry
core:

- `device-kind contract` (`DeviceKindDefinition`, `WebPack`, the slot types).
- `createWebRegistry` — the passive pack registry.
- `resolveDeviceKind` + capability overlays — a device's kind, from its role flags in priority order.
- `deviceViewModelUnion` — the terminal-generic VM-union composer.
- `createUnknownDeviceKind` — the `'unknown'` fallback factory.

## The app seam (why this package never imports an app)

Core owns exactly one device kind — `'unknown'`. Everything app-shaped enters
**behind a contract seam**, never as an import from an app, so the same package
serves every shell, with packs or without:

- **Role-flag vocabulary** — `DeviceRoleFlags` is an open
  `Record<string, boolean>`; a definition's `resolve.roleFlag` names a flag, and
  the app's strict role type flows in unchanged.
- **Generated VM schemas** — the generic `zGenericNodeViewModel` is
  *injected* (`createWebRegistry(schema)`, `deviceViewModelUnion(packs, schema)`,
  `createUnknownDeviceKind({ vmSchema })`). Each app ships its own per-product
  generated client, so the composer takes the schema rather than importing one.
- **Full device-detail record** — `DeviceDetailRecord` keeps only the identity
  fields (`id`, `macAddress`) a `detailHero` reads; an app's full generated
  `NodeDetail` is a superset and flows in unchanged.

## Boundary

Every gateway web shell imports the registry from here; neither this package
nor any core surface imports a pack. The boundary is a
`@typescript-eslint/no-restricted-imports` rule in this package's and
`@iot/ui`'s ESLint configs: it refuses any `packages/<name>/` path other than
`packages/core/`, and any `@iot/` package other than the framework's own
libraries (`@iot/ui`, `@iot/web-platform`, `@iot/mesh-condition`,
`@iot/agent-core`). A comment cannot disable it; an exemption has to be made in
the config itself.

## Roles

The gateway gives every route a minimum role (viewer < operator < owner) and
refuses a request below it. `generate:api` writes that table from the OpenAPI
document (`x-min-role`) into `src/shared/api/generated/route-roles.gen.ts`.

**Gate every write control on its operation.** `useCan('PUT /api/v1/gateway/site-name')`
says whether the signed-in role may do it, and `<Can do="…">` renders its
children only then. A whole form goes in `<RoleFieldset operation="…">`, which
disables its inputs and names the role that can change them. Hide a control a
role can never use, or disable it with `ROLE_REFUSAL` as its title. Until the
signed-in user is known, a control shows and the gateway decides. The
`e2e-roles` project in the reference console walks every screen as each role.

## Module pages

A pack adds a page to both gateway web apps through two `WebPack` fields, with
no change to either app or to the framework's navigation code:

- `routes`: the page's route objects. `composeWebPack` registers them
  (`shared/ui/module-page-slots.ts`), and each app's router mounts
  `getModuleRoutes()` inside its signed-in layout, after its own routes and
  before its catch-all. Each router is built on first render, after the app's
  `register-packs` has run.
- `navSections`: the page's rail entry. An item has a `path`, `label`, `icon`
  (a generic one when left out), `badge`, `devOnly` and `visibleWhen`; a section
  has a `label` and an `order`. The console rail draws the visible items after
  its own entries, in section `order` then registration order; it has no
  headings, so it lists the items alone.

`visibleWhen(context)` decides whether an item shows, and is read again on
every render, so a page comes and goes as the gateway changes. The context
(`NavContext`) is framework-owned and holds only what a module keys on:

- `radios`: each radio (`'subghz'`, `'2p4ghz'`) and the protocol it runs, from
  `GET /gateway/meshes` (the mesh entity's query, read only while some
  registered item has a `visibleWhen`);
- `isAdmin`: whether the signed-in user is an administrator, which each app
  supplies from its own session.

An item whose `path` is already one of the app's own rail entries adds no link:
it decorates that entry with its `badge`. With no pack contributing a page,
both apps' routes and rails are exactly their own. Each app's `register-packs`
lists the packs it composes. The reference application composes none of its
own; a repository that builds it adds packs at build time
(`GATEWAY_WEB_EXTRA_PACKS`, in `packs/demo/web/vite.config.ts`).

```ts
// A module page shown only while the 2.4 GHz radio runs the module's protocol.
const acmeWebPack: WebPack = {
  id: 'acme',
  routes: [{ path: '/acme', lazy: () => import('./acme.route') }],
  navSections: [
    {
      id: 'acme',
      label: 'Acme',
      items: [
        {
          path: '/acme',
          label: 'Acme',
          icon: IconAcme,
          visibleWhen: c =>
            c.radios.some(r => r.radio === '2p4ghz' && r.protocol === 'acme'),
        },
      ],
    },
  ],
}
```

## The console

`@iot/web-platform/console` is a gateway console a product's web app mounts
rather than copies: the shell around the signed-in pages (a rail with the
brand, the app's entries and the packs' pages, the header band each page's
`PageHeading` portals into, the side panel, the account menu with Change
password, the theme menu), the sign-in and welcome screens, the session
behind them (`useCurrentUser`, `RequireSession`), and the console's pages:
the dashboard, the Site List and Site Map, the device page (Overview,
Settings, and in a dev build Properties and Terminal), firmware, alarms,
settings, Users and Connect an Agent. The reference application uses it
(`packs/demo/web/src/app/console.ts` and `router.tsx`):

- `ConsoleConfig` names the brand (a `BrandConfig` with a `mark` for the
  collapsed rail), the tagline under the wordmark on the sign-in screens, and
  the rail's entries, each gated on an operation when it has one;
  `consoleNav` is the rail to the console's own pages.
- `buildConsoleRoutes(config, { pages, publicRoutes, moduleRoutes })` is the
  route table: sign-in and welcome open to anyone, then the signed-in shell
  with the console's pages, any pages of the app's own, the packs' pages and a
  not-found page. The platform's shared links to a device lead to the
  console's device page.
- `ConsoleProviders` holds the query client, Mantine with the app's theme,
  modals and notifications; the app adds its own providers inside (the
  firmware, mesh and device-log APIs the pages read).

The console's pages read the `WebPack` contract, so a pack adds to them with
no change here (`src/console/console-pack.test.tsx` composes a made-up pack
and finds each of these):

- the dashboard draws a pack's `dashboardTiles` after its own, in the region
  each names: `kpi`, `context` and `detail` are the General tab's rows, and
  `applications` is the Applications tab, shown only while a pack adds to it;
- the Settings page draws its `settingsSections` after its own in the group
  each names (`Site`, `Mesh` or `System`), and ungrouped ones after the
  groups;
- the device page's Properties tab draws its `propertyAnnotations` in a
  feature set's header, and a save on the Properties or Settings tab runs
  through its `propertySaveGuards`;
- the Settings tab's Device card draws its `deviceIdentityFacts` under the
  device's name; the device page hands its tabs `{ device }` through the
  router's outlet, where a fact reads it.

The device page draws a device kind's `overviewView` from the installed
registry, and a kind's view draws with the page's parts (`DeviceSummaryCard`,
`DetailSection`, `ToneBadge`, `useDeviceViewModel`).
`@iot/web-platform/console/test-utils` mounts the console's screens, or an
app's views inside them, against a stubbed gateway API.

## What else lives here

Beyond the registry, the package holds every generic web surface the shells
share: the pack composer (`src/app/compose-web-pack.ts`), the generic entities,
features and widgets (alarms, the asset list, the site map, firmware, mesh and
site settings), and the slot
registries a pack fills at composition (the `shared/ui/*-slots` modules). Code
is placed by what it knows: generic → here, design-system atoms → `@iot/ui`,
anything that knows one device kind → the pack that contributes that kind.

## Test tiers

`vitest.config.ts` defines these projects:

- `unit` — node, `src/**/*.test.ts`;
- `scripts` — node, `scripts/**/*.test.ts`;
- `jsdom` — `src/**/*.test.tsx`, except the two tiers below;
- `e2e` — `src/**/*.e2e.test.tsx`, run serially against a booted gateway-server;
- `browser` — `src/**/*.browser.test.tsx`, in headless Chromium.
