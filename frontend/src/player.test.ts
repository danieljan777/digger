import { describe, expect, it } from 'vitest'
import { pickDevice, startPositionMs } from './player'

describe('startPositionMs', () => {
  it('start position', () => {
    expect(startPositionMs(400_000, 35)).toBe(140_000)
    expect(startPositionMs(100_000, 60)).toBe(60_000)
    expect(startPositionMs(40_000, 60)).toBe(10_000)
    expect(startPositionMs(20_000, 35)).toBe(0)
  })
})

describe('pickDevice', () => {
  it('prefers the active device, else the first, else none', () => {
    const a = { id: 'a', name: 'Laptop', is_active: false }
    const b = { id: 'b', name: 'Telefon', is_active: true }
    expect(pickDevice([a, b])?.id).toBe('b')
    expect(pickDevice([a])?.id).toBe('a')
    expect(pickDevice([])).toBeNull()
  })
})
