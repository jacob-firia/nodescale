<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# @iot/web-platform

Guidance for working in `@iot/web-platform`, the framework's console library, for people and
coding agents. Its pages, widgets and entities are shared by every product's gateway console.

## A product option defaults to off

A shared widget takes a product option that defaults to off; a test pins its default output, and
only the app turns it on.

So a change one product's console wants never changes what another product's console shows. Pin
the default output in the widget's existing tests, and put the option-on tests in a new
`*.reference.test.ts` beside them.

## The device Settings tab is the one home for a node's settings

The device Settings tab is the one home for operator-editable settings; no other page edits them,
except the developer-only Properties tab.

A production build shows a device in two tabs, Overview and Settings; Properties and Terminal are
developer surfaces. So a setting an operator needs (a node's name, its location, a setting its
spec marks for commissioning, an alarm threshold, whether it is in service) has to be reachable
from Settings, or a production console cannot change it. A card elsewhere may show a setting's
value and link to the tab, never edit it. The tab's rows come from the schema's hints and the
commissioning checklist, never from a named feature set or property
(`src/console/device/settings-tab/settings-tab.rules.ts`).
