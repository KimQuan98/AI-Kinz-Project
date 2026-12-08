// Ticking several captions in the caption list and deleting them together
// (owner request). Browser behaviour: tests/e2e/phase3_m6_flow.py.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { Timeline } from '../../types/video'
import { captionTracks, deleteCues } from './captionCommands'
import type { EditResult } from './commands'
import { allState, liveChecks, toggleCheck } from './cueChecks'

const ROOT = fileURLToPath(new URL('../../../../', import.meta.url))
const base = JSON.parse(readFileSync(join(ROOT, 'tests/fixtures/timeline/commands/base.json'), 'utf-8')) as { timeline: Timeline }
const IDS = ['q1', 'q2', 'q3', 'q4', 'q5']
const ok = (r: EditResult): Timeline => { if (!r.ok) throw new Error(r.error); return r.doc }
const sorted = (s: Set<string>) => [...s].sort()

describe('ticking captions', () => {
  it('a click ticks one caption and a second click unticks it', () => {
    const a = toggleCheck(new Set(), IDS, 1, null, false)
    expect(sorted(a)).toEqual(['q2'])
    expect(sorted(toggleCheck(a, IDS, 1, 1, false))).toEqual([])
  })
  it('shift+click ticks every caption between the last click and this one, in either direction', () => {
    const a = toggleCheck(new Set(), IDS, 1, null, false)
    expect(sorted(toggleCheck(a, IDS, 3, 1, true))).toEqual(['q2', 'q3', 'q4'])
    expect(sorted(toggleCheck(new Set(['q5']), IDS, 0, 4, true))).toEqual(['q1', 'q2', 'q3', 'q4', 'q5'])
  })
  it('shift+click on a ticked caption unticks the range', () => {
    expect(sorted(toggleCheck(new Set(IDS), IDS, 3, 1, true))).toEqual(['q1', 'q5'])
  })
  it('without an anchor, shift+click ticks just one caption', () => {
    expect(sorted(toggleCheck(new Set(), IDS, 2, null, true))).toEqual(['q3'])
  })
  it('ticks of deleted captions are dropped, in track order', () => {
    expect(liveChecks(new Set(['q4', 'gone', 'q1']), IDS)).toEqual(['q1', 'q4'])
  })
  it('the Select all box is empty, mixed or full', () => {
    expect(allState(0, 5)).toBe('none')
    expect(allState(2, 5)).toBe('some')
    expect(allState(5, 5)).toBe('all')
  })
  it('the ticked captions are deleted in one edit (one undo step)', () => {
    const doc = structuredClone(base.timeline)
    captionTracks(doc)[0]!.cues = IDS.map((id, i) => ({ id, start_us: i * 2_000_000, end_us: i * 2_000_000 + 1_000_000, text: id }))
    const ticked = liveChecks(toggleCheck(new Set(['q2']), IDS, 3, 1, true), IDS)
    const after = ok(deleteCues(doc, ticked))
    expect(captionTracks(after)[0]!.cues.map((c) => c.id)).toEqual(['q1', 'q5'])
    expect(captionTracks(doc)[0]!.cues).toHaveLength(5)                     // the original document is unchanged
  })
})
