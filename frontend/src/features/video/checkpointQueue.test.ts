// M6 S2 review: a manual checkpoint asked for during another save must not be dropped.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { CheckpointQueue, type SaveOutcome } from './checkpointQueue'

const HERE = fileURLToPath(new URL('.', import.meta.url))
const flush = async () => { for (let i = 0; i < 10; i++) await Promise.resolve() }

/** A fake server and save loop with the same rules as useSequence.runSave:
 *  one save at a time ('busy' otherwise); each save stores the document as it is when sent. */
function harness() {
  const revisions: { reason: string; label?: string; doc: string }[] = []
  let inFlight = false
  let doc = 'v0'
  let conflict = false
  let failNext = false
  const gates: (() => void)[] = []
  const q = new CheckpointQueue()
  const save = async (reason: string, label?: string): Promise<SaveOutcome> => {
    if (inFlight) return 'busy'
    inFlight = true
    const sent = doc
    await new Promise<void>((r) => gates.push(r))          // held until the test releases it
    inFlight = false
    let out: SaveOutcome = 'ok'
    if (failNext) { failNext = false; out = 'failed' }
    else revisions.push({ reason, label, doc: sent })
    if (reason !== 'manual') void q.drain()                 // as runSave's finally does
    return out
  }
  q.connect((label) => save('manual', label), () => conflict)
  return {
    q, revisions, save,
    edit: (d: string) => { doc = d },
    release: async () => { gates.shift()!(); await flush() },
    pending: () => gates.length,
    setConflict: (c: boolean) => { conflict = c },
    failNext: () => { failNext = true },
  }
}

describe('CheckpointQueue: manual saves are queued, never dropped', () => {
  it('an import checkpoint during an autosave is saved after it, pinned with its label, with the imported cues', async () => {
    const h = harness()
    h.edit('v1')
    const auto = h.save('autosave')                          // 1. a save is in flight and held
    await flush()
    h.edit('v1+imported cues')                              // 2. the import is applied meanwhile …
    let done = false
    void h.q.request('Captions imported from lines.vtt').then(() => { done = true })
    await flush()
    expect(h.q.size).toBe(1)                                // … and its checkpoint waits instead of being dropped
    expect(done).toBe(false)
    await h.release()                                       // 3. the first save finishes
    await auto
    expect(h.revisions).toEqual([{ reason: 'autosave', label: undefined, doc: 'v1' }])
    expect(h.pending()).toBe(1)                             // the checkpoint's own save started at once
    await h.release()
    expect(h.revisions[1]).toEqual({ reason: 'manual', label: 'Captions imported from lines.vtt', doc: 'v1+imported cues' })   // 4.
    expect(h.q.size).toBe(0)
    expect(done).toBe(true)
  })

  it('several requests are saved in order, each with its own label', async () => {
    const h = harness()
    void h.save('autosave'); await flush()
    void h.q.request('A'); void h.q.request(); void h.q.request('B')
    expect(h.q.labels).toEqual(['A', undefined, 'B'])
    for (let i = 0; i < 4; i++) await h.release()
    expect(h.revisions.map((r) => r.label)).toEqual([undefined, 'A', undefined, 'B'])
  })

  it('a failed attempt stays queued and is retried as the same labelled manual save; its promise still resolves', async () => {
    const h = harness()
    h.failNext()
    let done = false
    void h.q.request('Captions imported from x.srt').then(() => { done = true })
    await flush()
    await h.release()
    expect(done).toBe(true)
    expect(h.revisions).toEqual([])
    expect(h.q.labels).toEqual(['Captions imported from x.srt'])
    void h.q.drain()                                         // the retry timer or the next edit
    await flush(); await h.release()
    expect(h.revisions).toEqual([{ reason: 'manual', label: 'Captions imported from x.srt', doc: 'v0' }])
  })

  it('a conflict pauses the queue; keeping mine saves first, then the checkpoint on top', async () => {
    const h = harness()
    h.setConflict(true)
    void h.q.request('Captions imported from c.vtt')
    await flush()
    expect(h.pending()).toBe(0)                             // nothing is sent while the conflict is open
    h.setConflict(false)
    void h.save('keep_mine'); await flush()
    await h.release()                                        // keep_mine, then its finally drains the queue
    await h.release()
    expect(h.revisions.map((r) => [r.reason, r.label])).toEqual([['keep_mine', undefined], ['manual', 'Captions imported from c.vtt']])
  })

  it('clear() drops the waiting requests and resolves their promises', async () => {
    const h = harness()
    h.setConflict(true)
    let done = false
    void h.q.request('X').then(() => { done = true })
    h.q.clear()
    await flush()
    expect(done).toBe(true)
    expect(h.q.size).toBe(0)
  })

  it('a drain asked for while one is running is not lost', async () => {
    let calls = 0
    let resolveSave: ((o: SaveOutcome) => void) | null = null
    const q = new CheckpointQueue(() => { calls++; return new Promise<SaveOutcome>((r) => { resolveSave = r }) }, () => false)
    void q.request('one')
    await flush()
    resolveSave!('busy')                                     // the first attempt found another save running …
    void q.drain()                                           // … which ended before the loop noticed
    await flush()
    expect(calls).toBe(2)
  })
})

describe('CheckpointQueue: clear() while a save is in flight (S2 follow-up review)', () => {
  /** A save callback that records each label and holds its promise until the test settles it. */
  function held() {
    const calls: (string | undefined)[] = []
    const settle: ((o: SaveOutcome) => void)[] = []
    const q = new CheckpointQueue((label) => { calls.push(label); return new Promise<SaveOutcome>((r) => settle.push(r)) }, () => false)
    return { q, calls, settle }
  }

  for (const old of ['ok', 'failed'] as const) {
    it(`a request queued after clear() survives the cleared save finishing (${old}), is saved, and its promise resolves`, async () => {
      const { q, calls, settle } = held()
      let oldDone = false
      void q.request('Captions imported from a.vtt').then(() => { oldDone = true })   // 1. sequence A's save starts …
      await flush()
      expect(calls).toEqual(['Captions imported from a.vtt'])                        // … and is held
      q.clear()                                                                      // 2. sequence B is opened
      await flush()
      expect(oldDone).toBe(true)
      expect(q.size).toBe(0)
      let newDone = false
      void q.request('Captions imported from b.vtt').then(() => { newDone = true })  // 3. B queues its own checkpoint
      await flush()
      expect(q.labels).toEqual(['Captions imported from b.vtt'])
      settle[0]!(old)                                                                // 4. A's old save returns
      await flush()
      expect(q.labels).toEqual(['Captions imported from b.vtt'])                     // 5. B's request is still there …
      expect(calls).toEqual(['Captions imported from a.vtt', 'Captions imported from b.vtt'])   // … and was passed to save
      expect(newDone).toBe(false)                                                    // its promise waits for its own save
      settle[1]!('ok')
      await flush()
      expect(newDone).toBe(true)
      expect(q.size).toBe(0)
    })
  }
})

describe('useSequence uses the queue for every manual save', () => {
  const src = readFileSync(join(HERE, 'useSequence.ts'), 'utf-8')
  it('saveNow queues, finished saves drain, the retry timer retries the checkpoint, Take theirs clears it', () => {
    expect(src).toContain('await checkpoints.request(label)')
    expect(src).toContain("if (reason !== 'manual') void checkpoints.drain()")
    expect(src).toContain("if (checkpoints.size) void checkpoints.drain(); else void runSave('autosave')")
    expect(src).toContain('checkpoints.clear()                     // the edits they would have saved were discarded')
    expect(src).not.toMatch(/if \(!s\.sid \|\| !s\.doc \|\| inFlight\.current\) return\b/)
  })
  it('a save updates `latest` at once, so a queued save sends the new base revision', () => {
    expect(src).toContain('const update = useCallback((fn: (x: Local) => Local) => { latest.current = fn(latest.current); setSt(fn) }, [])')
  })
})
