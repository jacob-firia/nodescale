// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Settings-page section slot mechanism.
 *
 * The twin of `nav-badge-slots`: `shared/ui` keeps only the registry, so the
 * settings page can render a pack's sections without importing the pack. A pack
 * contributes its own settings (installation defaults, say) here; a no-pack app
 * gets an empty registry and a settings page with only the core sections.
 *
 * Sections declare the group they join (`"Infrastructure"`) rather than
 * creating one — a pack adds to the settings page, it does not restructure it.
 * Registration order is preserved within an `order` tie so a pack that
 * registers two sections gets them back in the order it declared them.
 *
 * Registration happens at app boot, before the settings route can render.
 */
import type { SettingsSection } from '../../device-registry/contract'

const sections: SettingsSection[] = []

/**
 * Register a pack-contributed settings section.
 *
 * Idempotent by `id` — re-registering replaces the previous entry in place
 * rather than duplicating it, so the eager and lazy composition paths can both
 * run without the settings page rendering a section twice.
 */
export function registerSettingsSection(section: SettingsSection): void {
  const existing = sections.findIndex(s => s.id === section.id)
  if (existing === -1) sections.push(section)
  else sections[existing] = section
}

/** Registered sections for a group, in `order` then registration order. */
export function getSettingsSections(
  group?: string
): readonly SettingsSection[] {
  return sections
    .filter(s => s.group === group)
    .sort((a, b) => (a.order ?? 0) - (b.order ?? 0))
}

/** Test seam — drops every registration. */
export function clearSettingsSections(): void {
  sections.length = 0
}
