// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Minimal, boundary-only ESLint flat config for @iot/ui.
//
// This config exists for ONE reason: to enforce the framework boundary in CI —
// the framework's web code imports no pack's or product's code. It deliberately
// carries NO style/recommended presets: a broad rule set would drown the
// boundary signal in existing style findings in a package this config does not
// otherwise lint, and `pnpm --filter @iot/ui lint` would stop being green.
//
// Keep this shape identical to packages/core/web-platform/eslint.config.js. A
// boundary-lint check probes every config, with and without a disable comment.
//
// THE BOUNDARY IS UN-DISABLABLE, by two mechanisms that back each other up.
//
// It is declared as `@typescript-eslint/no-restricted-imports` — its own rule
// identity, separate from the core `no-restricted-imports` that carries
// design-system and test-import bans elsewhere — and `no-restricted-disable`
// forbids suppressing that name, including via the blanket directives
// (`/* eslint-disable */`, a bare `// eslint-disable-next-line`) that name no
// rule and would otherwise take it down with everything else.
//
// `noInlineConfig` nonetheless STAYS here, where the sibling configs dropped it.
// Those register a full rule set and need ordinary suppressions to keep working;
// this one deliberately registers almost nothing, and src carries `eslint-disable`
// comments naming rules it does not have (@typescript-eslint/*, react-hooks/*).
// Honouring a directive for an unregistered rule is a hard ERROR — "Definition
// for rule 'react-hooks/exhaustive-deps' was not found" — not a warning, and no
// `reportUnusedDisableDirectives` setting suppresses it. So a boundary-only
// config must ignore directives to stay green. The disable ban above is then
// inert, and kept on purpose: it is what catches the bypass if this config ever
// grows a real rule set and drops the flag.

import tseslint from 'typescript-eslint'
import comments from '@eslint-community/eslint-plugin-eslint-comments'

const PACK_BOUNDARY_MESSAGE =
  "The framework's web packages import no pack or product code; a pack plugs in through the contract's fields — extraction boundary"

export default tseslint.config(
  {
    files: ['src/**/*.{ts,tsx}'],
    linterOptions: {
      noInlineConfig: true,
    },
    languageOptions: {
      parser: tseslint.parser,
      ecmaVersion: 2022,
      sourceType: 'module',
    },
    plugins: {
      '@typescript-eslint': tseslint.plugin,
      'eslint-comments': comments,
    },
    rules: {
      'eslint-comments/no-restricted-disable': [
        'error',
        '@typescript-eslint/no-restricted-imports',
      ],
      '@typescript-eslint/no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              // A pack's or product's code, by path: any `packages/<name>/` but the
              // framework's own `packages/core/`.
              regex: '(^|/)packages/(?!core/)[^/]+/',
              message: PACK_BOUNDARY_MESSAGE,
            },
            {
              // A pack's or product's code, by package name: any `@iot/` package but
              // the framework's own libraries.
              regex:
                '^@iot/(?!(ui|web-platform|mesh-condition|agent-core)(/|$))',
              message: PACK_BOUNDARY_MESSAGE,
            },
          ],
        },
      ],
    },
  },
  {
    ignores: ['dist/**', 'node_modules/**'],
  }
)
