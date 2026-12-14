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
 * The Zigbee pack's console page. It is composed by a gateway console, so it
 * must never import one: a console import here would make the pack and the
 * console depend on each other, and the pack could not be left out alone.
 */
export default tseslint.config(
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['src/**/*.{ts,tsx}'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'module',
      parserOptions: { ecmaFeatures: { jsx: true } },
      globals: { ...globals.browser, ...globals.es2021 },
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
        },
      },
    },
    rules: {
      'react/react-in-jsx-scope': 'off',
      'react/prop-types': 'off',
      'react/jsx-uses-vars': 'error',
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'warn',
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_' },
      ],
      ...jsxA11y.flatConfigs.strict.rules,
      'jsx-a11y/label-has-associated-control': 'off',
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: [
                '@iot/demo-gateway-web',
                '@iot/demo-gateway-web/*',
                '**/demo/web/src/**',
              ],
              message:
                'A pack never imports a gateway console: the console composes the pack.',
            },
          ],
        },
      ],
    },
  },
  { ignores: ['dist/**', 'node_modules/**', 'src/generated/**', '**/*.d.ts'] },
  eslintConfigPrettier
)
