<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# @iot/ui

Guidance for working in the `@iot/ui` shared component library, for people and coding agents.

## Project Overview

`@iot/ui` is the framework's design-system library. Source-consumed (no build step): `main` points at `./src/index.ts`. Atoms, layouts, widgets, hooks, and shared utilities live here. Consumed by `@iot/web-platform` and by each product's web apps.

## Visual Verification Policy

There is no Storybook. A component here has no route of its own, so verify it through a consuming
app: change it, then drive the page that uses it in a browser (the Playwright MCP, for an agent)
against a running dev server of that app, such as the reference application's gateway web app. Because this package is shared, check at least one page in each
consumer when the change is not obviously local.

**Atoms do not need the VM pattern** — props-only already. A `*.test.tsx` in the jsdom tier covers
their rendering; a `*.browser.test.tsx` covers real-Chromium layout and stability
(`pnpm test:browser <file>`).

## Key Rules

- All exports are source-based via `package.json` `exports`. Subpath imports: `@iot/ui/atoms`, `@iot/ui/widgets/*`, `@iot/ui/layouts`, `@iot/ui/shared/hooks`.
- Peer dependencies declared broadly — consumers install their own Mantine, React, React Router, TanStack, etc.
