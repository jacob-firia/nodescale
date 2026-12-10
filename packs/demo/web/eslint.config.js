// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import js from '@eslint/js'
import tseslint from 'typescript-eslint'
import react from 'eslint-plugin-react'
import reactHooks from 'eslint-plugin-react-hooks'
import jsxA11y from 'eslint-plugin-jsx-a11y'
import { fixupPluginRules } from '@eslint/compat'
import eslintConfigPrettier from 'eslint-config-prettier'
import globals from 'globals'

/**
 * Lint config for the reference application's gateway console.
 *
 * A flat config of the recommended JS and TypeScript rules, with React, hooks and accessibility
 * rules. The console talks to the backend through the web platform's API client, generated from
 * the reference application's own API.
 */
export default tseslint.config(
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['src/**/*.{ts,tsx}'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'module',
      parserOptions: {
        ecmaFeatures: { jsx: true },
      },
      globals: {
        ...globals.browser,
        ...globals.es2021,
        React: 'readonly',
      },
    },
    plugins: {
      react,
      'react-hooks': fixupPluginRules(reactHooks),
      'jsx-a11y': jsxA11y,
    },
    settings: {
      react: { version: 'detect' },
      'jsx-a11y': {
        polymorphicPropName: 'component',
        components: {
          ActionIcon: 'button',
          Button: 'button',
          UnstyledButton: 'button',
          TextInput: 'input',
          PasswordInput: 'input',
        },
      },
    },
    rules: {
      'react/react-in-jsx-scope': 'off',
      'react/prop-types': 'off',
      'react/jsx-uses-react': 'off',
      'react/jsx-uses-vars': 'error',

      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'warn',

      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_' },
      ],
      '@typescript-eslint/no-explicit-any': 'warn',

      ...jsxA11y.flatConfigs.strict.rules,
      'jsx-a11y/label-has-associated-control': 'off',
    },
  },
  {
    files: ['src/**/*.test.{ts,tsx}'],
    languageOptions: {
      globals: {
        ...globals.browser,
        describe: 'readonly',
        it: 'readonly',
        expect: 'readonly',
        beforeEach: 'readonly',
        afterEach: 'readonly',
        vi: 'readonly',
      },
    },
  },
  {
    // Type-declaration files legitimately use empty augmentation interfaces and
    // `any` (mirroring the upstream matcher typings); not lint-worthy here.
    ignores: ['dist/**', 'node_modules/**', '**/*.d.ts'],
  },
  eslintConfigPrettier
)
