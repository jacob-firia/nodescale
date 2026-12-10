// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

export function mergeClassNames(base: string | undefined, custom?: string): string {
  if (!base) return custom ?? ''
  return custom ? `${base} ${custom}` : base
}
