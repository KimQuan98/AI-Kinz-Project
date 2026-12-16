import { describe, expect, it } from 'vitest'
import { shortName, versionNumbers } from './versionNumbers'

const v = (id: string, t: number) => ({ id, created_at: `2026-12-16T10:00:0${t}.000000Z` })

describe('versionNumbers (S7-F3 review correction 1)', () => {
  it('numbers live and removed versions together, by creation', () => {
    const n = versionNumbers([v('c', 3)], [v('b', 2), v('a', 1)])
    expect([n.get('a'), n.get('b'), n.get('c')]).toEqual([1, 2, 3])
  })

  it('keeps every number when versions are removed and restored', () => {
    const before = versionNumbers([v('a', 1), v('b', 2), v('c', 3)], [])
    const removed = versionNumbers([v('c', 3)], [v('a', 1), v('b', 2)])
    const restored = versionNumbers([v('b', 2), v('c', 3)], [v('a', 1)])
    for (const n of [removed, restored]) expect([...n.entries()].sort()).toEqual([...before.entries()].sort())
  })

  it('never gives two versions the same number', () => {
    const n = versionNumbers([v('x', 1), v('y', 1)], [v('x', 1)])
    expect(n.size).toBe(2)
    expect(new Set(n.values()).size).toBe(2)
  })

  it('names a version the same way everywhere', () => {
    expect(shortName(2, 'Two')).toBe('V2 · Two')
    expect(shortName(3, null)).toBe('V3')
  })
})
