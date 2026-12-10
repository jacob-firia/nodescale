// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Copy text to the clipboard, returning whether it succeeded.
 *
 * The gateway UI is commonly served over plain HTTP on a LAN hostname, which is
 * not a secure context, so `navigator.clipboard` is undefined. Fall back to a
 * hidden-textarea + `document.execCommand('copy')` in that case.
 */
export async function copyToClipboard(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // Either no Clipboard API (insecure context) or the write was rejected.
    return legacyCopy(text)
  }
}

function legacyCopy(text: string): boolean {
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  textarea.focus()
  textarea.select()
  try {
    return document.execCommand('copy')
  } catch {
    return false
  } finally {
    document.body.removeChild(textarea)
  }
}
