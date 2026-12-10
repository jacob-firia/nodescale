<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The reference console

Guidance for working in `demo-gateway-web`, the reference application's gateway console, for
people and coding agents. The app is the reference application's brand, its device kind (the
environmental sensor: its registration in `src/app/device-registry.ts`, its views in
`src/env-sensor/`) and its composition of the platform's console (`@iot/web-platform/console`),
where the pages themselves live.

## Every page names itself on its browser tab

Each page calls `usePageTitle('<page>')`, so its tab reads "<page> | NodeScale" rather
than the app's name alone; the device page names the device once it loads. `PageHeading` sets no
title, so a platform screen the console mounts gets its title from a small wrapper in the
console's route table. `src/app/page-titles.test.tsx` renders every route of this app and fails on
one without its own title, including a route added later.
