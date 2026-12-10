// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// ESLint flat config for @iot/web-platform, the framework's generic web runtime.
//
// The framework's web code imports no pack's or product's code, and reaches a pack only
// through the contract's fields. This package is where that boundary matters most, so it
// carries the full rule set, the same as an app's.
//
// THE BOUNDARY HAS ITS OWN RULE IDENTITY, AND THAT IDENTITY IS UN-DISABLABLE.
// It is declared as `@typescript-eslint/no-restricted-imports` — the extension
// rule, same behaviour as the core one — while the design-system and test-import
// bans stay on core `no-restricted-imports`. Splitting the two buys two things a
// single shared rule name cannot:
//
//   1. `eslint-comments/no-restricted-disable` can ban suppressions of the
//      boundary alone, including the blanket forms (`/* eslint-disable */`, a
//      bare `// eslint-disable-next-line`) that name no rule and would otherwise
//      take it down with everything else. The test tiers keep their ordinary
//      `// eslint-disable-next-line no-restricted-imports -- needs waitFor`
//      escape hatch, which a ban on the shared name would have destroyed.
//   2. A later config block that re-declares the test-import ban cannot drop the
//      boundary by accident. Flat config REPLACES a rule rather than
//      merging it, so under one shared name every such block would have to restate the
//      boundary or silently lose it.
//
// An exemption is therefore a config-level decision, visible in this file, rather
// than a comment buried in a source file. Keep this shape identical in every web
// package that carries the boundary (@iot/ui's config too); a boundary-lint check
// probes each, with and without a disable comment.
import js from '@eslint/js'
import tseslint from 'typescript-eslint'
import react from 'eslint-plugin-react'
import reactHooks from 'eslint-plugin-react-hooks'
import jsxA11y from 'eslint-plugin-jsx-a11y'
import comments from '@eslint-community/eslint-plugin-eslint-comments'
import eslintConfigPrettier from 'eslint-config-prettier'
import globals from 'globals'

// Design-system and folder-shape import bans, on core `no-restricted-imports`.
// Hoisted because flat config REPLACES a rule rather than merging it, so any
// block that re-declares the rule has to restate every pattern it still wants.
const DESIGN_SYSTEM_PATTERNS = [
  {
    group: ['@mui/*', '@chakra-ui/*', '@headlessui/*'],
    message:
      'Use @mantine/core components. This project standardizes on Mantine v8.',
  },
  {
    group: ['@mantine/core/lib/*'],
    message:
      'Import from @mantine/core directly: import { Button } from "@mantine/core"',
  },
  {
    group: [
      '**/shared/utils/*',
      '**/shared/helpers/*',
      '**/shared/constants/*',
      '**/shared/types/*',
      '**/shared/components/*',
    ],
    message:
      'shared/ may only contain ui/, hooks/, lib/, config/. Move this to the appropriate subfolder.',
  },
]

// The framework boundary, on its own rule identity (see the header).
const PACK_BOUNDARY_MESSAGE =
  "The framework's web packages import no pack or product code; a pack plugs in through the contract's fields — extraction boundary"
const PACK_BOUNDARY = [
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
        regex: '^@iot/(?!(ui|web-platform|mesh-condition|agent-core)(/|$))',
        message: PACK_BOUNDARY_MESSAGE,
      },
    ],
  },
]

export default tseslint.config(
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['src/**/*.{ts,tsx}'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'module',
      parser: tseslint.parser,
      parserOptions: { ecmaFeatures: { jsx: true } },
      globals: { ...globals.browser, ...globals.es2021, React: 'readonly' },
    },
    plugins: {
      react,
      'react-hooks': reactHooks,
      'jsx-a11y': jsxA11y,
      'eslint-comments': comments,
      '@typescript-eslint': tseslint.plugin,
    },
    settings: {
      react: { version: 'detect' },
      'jsx-a11y': {
        polymorphicPropName: 'component',
        components: {
          ActionIcon: 'button',
          Button: 'button',
          UnstyledButton: 'button',
          Image: 'img',
          TextInput: 'input',
          NumberInput: 'input',
          PasswordInput: 'input',
          Textarea: 'textarea',
          Select: 'select',
          NativeSelect: 'select',
          Checkbox: 'input',
          Radio: 'input',
          Switch: 'input',
          Modal: 'dialog',
          Drawer: 'dialog',
          Paper: 'div',
          Card: 'article',
        },
      },
    },
    rules: {
      // The boundary may not be switched off from inside a source file. Scoped
      // to the boundary's own rule name so ordinary suppressions of the core
      // rule keep working — see the header note.
      'eslint-comments/no-restricted-disable': [
        'error',
        '@typescript-eslint/no-restricted-imports',
      ],
      '@typescript-eslint/no-restricted-imports': PACK_BOUNDARY,

      // React
      'react/react-in-jsx-scope': 'off', // Not needed in React 18+
      'react/prop-types': 'off', // Using TypeScript
      'react/jsx-uses-react': 'off',
      'react/jsx-uses-vars': 'error',

      // React Hooks
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'warn',

      // TypeScript
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_' },
      ],
      '@typescript-eslint/no-explicit-any': 'warn',
      '@typescript-eslint/no-unused-expressions': [
        'error',
        { allowShortCircuit: true, allowTernary: true },
      ],

      // Design system enforcement. The boundary is a separate rule, above.
      'no-restricted-imports': ['error', { patterns: DESIGN_SYSTEM_PATTERNS }],
      // <table> and <a> intentionally not restricted: DataTable uses native
      // <table> for TanStack virtualization, Leaflet attribution uses <a> in
      // HTML strings.
      'no-restricted-syntax': [
        'warn',
        {
          selector: 'JSXIdentifier[name="button"]',
          message: 'Use <Button> from @mantine/core instead of <button>.',
        },
        {
          selector: 'JSXIdentifier[name="input"]',
          message:
            'Use Mantine input components (TextInput, NumberInput, etc.) instead of <input>.',
        },
        {
          selector: 'JSXIdentifier[name="select"]',
          message: 'Use <Select> from @mantine/core instead of <select>.',
        },
        {
          selector: 'JSXIdentifier[name="textarea"]',
          message: 'Use <Textarea> from @mantine/core instead of <textarea>.',
        },
      ],

      // Accessibility (jsx-a11y strict preset), with Mantine-aware
      // adjustments.
      ...jsxA11y.flatConfigs.strict.rules,
      'jsx-a11y/label-has-associated-control': 'off',
      'jsx-a11y/no-noninteractive-element-to-interactive-role': [
        'warn',
        { article: ['button'] },
      ],
      'jsx-a11y/click-events-have-key-events': 'warn',
      'jsx-a11y/no-noninteractive-element-interactions': 'warn',
      'jsx-a11y/no-autofocus': ['warn', { ignoreNonDOM: true }],
      'jsx-a11y/interactive-supports-focus': 'error',
      'jsx-a11y/tabindex-no-positive': 'error',
    },
  },
  {
    files: ['src/**/*.test.{ts,tsx}'],
    languageOptions: {
      globals: {
        ...globals.browser,
        describe: 'readonly',
        it: 'readonly',
        test: 'readonly',
        expect: 'readonly',
        beforeAll: 'readonly',
        beforeEach: 'readonly',
        afterAll: 'readonly',
        afterEach: 'readonly',
        vi: 'readonly',
      },
    },
    rules: {
      // Async DOM polling is banned in the unit/jsdom tiers — it can hang
      // forever. Re-declaring the rule replaces the design-system patterns for
      // these files and leaves the boundary untouched: it is a separate rule.
      'no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: '@testing-library/react',
              importNames: ['waitFor', 'act'],
              message:
                'Async DOM polling (waitFor, act) is banned in Layer 1/2 tests — it can hang forever. Use getBy* or queryBy* instead.',
            },
            {
              name: '@testing-library/react',
              importNames: ['fireEvent'],
              message:
                'Use userEvent from @testing-library/user-event instead of fireEvent for realistic user simulation.',
            },
          ],
        },
      ],
    },
  },
  {
    // E2E tier: waitFor is appropriate — it drives a real server's async state.
    files: ['src/**/*.e2e.test.{ts,tsx}'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: '@testing-library/react',
              importNames: ['fireEvent'],
              message:
                'Use userEvent from @testing-library/user-event instead of fireEvent for realistic user simulation.',
            },
          ],
        },
      ],
    },
  },
  {
    ignores: [
      'dist/**',
      'node_modules/**',
      // Per-product codegen output, not source (see openapi-ts.config.ts).
      'src/shared/api/generated/**',
    ],
  },
  eslintConfigPrettier
)
