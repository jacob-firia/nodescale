// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What a test of the console's screens, or of an app's views inside them,
 * mounts them with: a stubbed gateway API, the providers the screens read,
 * and device fixtures typed against the generated client.
 */
export { asWire, envelope, stubApi, type StubAnswer, type StubRoute } from './api-stub'
export { renderWithApp } from './render'
export * from './device-fixtures'
