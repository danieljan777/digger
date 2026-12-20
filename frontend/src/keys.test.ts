import { describe, expect, it } from 'vitest'
import { keyToAction } from './keys'

describe('keyToAction', () => {
  it('maps keys', () => {
    expect(keyToAction('ArrowUp')).toBe('take')
    expect(keyToAction('W')).toBe('take')
    expect(keyToAction('d')).toBe('skip')
    expect(keyToAction('ArrowRight')).toBe('skip')
    expect(keyToAction(' ')).toBe('toggle')
    expect(keyToAction('ArrowLeft')).toBe('back20')
    expect(keyToAction('S')).toBe('fwd20')
    expect(keyToAction('x')).toBeNull()
  })
})
