// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { fitPadding } from './fit-padding.rules'

const SIZE = { width: 800, height: 600 }

describe('fitPadding', () => {
  it('keeps only the clearance when there are no controls', () => {
    expect(fitPadding([], SIZE, 40)).toEqual({
      topLeft: [40, 40],
      bottomRight: [40, 40],
    })
  })

  it('frames the markers below a top control and above a bottom one', () => {
    const layers = { left: 740, right: 784, top: 16, bottom: 60 }
    const legend = { left: 16, right: 160, top: 470, bottom: 584 }
    const locate = { left: 740, right: 784, top: 540, bottom: 584 }
    expect(fitPadding([layers, legend, locate], SIZE, 40)).toEqual({
      topLeft: [40, 100],
      bottomRight: [40, 170],
    })
  })

  it('ignores a control that is not drawn', () => {
    const hidden = { left: 0, right: 0, top: 0, bottom: 0 }
    expect(fitPadding([hidden], SIZE, 40).topLeft).toEqual([40, 40])
  })

  it('never pads away the whole map', () => {
    const tall = { left: 0, right: 40, top: 0, bottom: 290 }
    const low = { left: 0, right: 40, top: 310, bottom: 600 }
    const { topLeft, bottomRight } = fitPadding([tall, low], SIZE, 40)
    expect(topLeft[1] + bottomRight[1]).toBeLessThanOrEqual(SIZE.height)
  })
})
