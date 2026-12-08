// E opens the selected caption in the Captions tab (owner request, S4 follow-up): one key, no conflict, documented.
import { describe, expect, it } from 'vitest'
import { duplicateBindings, helpRows, KEYMAP, matchKey, reservedBindings, shortcutHint } from './keymap'

const key = (k: string, o: Partial<{ ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean }> = {}) =>
  ({ key: k, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...o })

describe('E: edit the selected caption', () => {
  it('is E alone, not with Ctrl, Shift or Alt', () => {
    expect(matchKey(key('e'))).toBe('openCaption')
    expect(matchKey(key('E'))).toBe('openCaption')                     // Caps Lock
    expect(matchKey(key('E', { shiftKey: true }))).toBeNull()
    expect(matchKey(key('e', { ctrlKey: true }))).toBeNull()
    expect(matchKey(key('e', { altKey: true }))).toBeNull()
  })
  it('conflicts with no other binding or browser key', () => {
    expect(KEYMAP.filter((b) => b.key === 'e')).toHaveLength(1)
    expect(duplicateBindings()).toEqual([])
    expect(reservedBindings()).toEqual([])
  })
  it('is in the shortcut guide with the double-click gesture', () => {
    const rows = helpRows().find((g) => g.group === 'Clip and caption editing')!.rows
    expect(rows.some((r) => r.keys.includes('E') && /Captions tab/.test(r.help) && !r.mouse)).toBe(true)
    expect(rows.some((r) => r.keys.includes('Double-click a caption') && r.mouse)).toBe(true)
    expect(shortcutHint('openCaption')).toBe('E')
  })
})
