// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The name of the base feature set, which every node carries. The console and
 * the product web apps name the set through this constant rather than spelling
 * it. It equals the gateway's `NODE_SET` (the core data-model fragment,
 * `shared/features_core.py`), and `node-set.test.ts` keeps the two equal.
 */
export const NODE_SET = 'node'
