import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { RenderEntry } from '../../types/video'
import { NO_SELECTION, RetryGate, applyJob, canDelete, canRetry, deletable, deleteSummary, selection } from './exportState'
import type { Selection, SelectionAction } from './exportState'

// Export manager (owner follow-up after M7): Retry runs the same render again,
// so its entry is updated in place; one retry request per render at a time;
// Export lives in the stage bar, not in the AI Assistant.

const entry = (id: string, status: string, attempt = 1): RenderEntry => ({
  job: { id, project_id: 'p', type: 'video.render', status, progress: 40, current_step: 'Rendering', output_media_id: null,
    error_summary: status === 'failed' ? 'encoder exploded' : null, attempt, retry_of_job_id: null, created_at: '', updated_at: '',
    started_at: null, finished_at: null, cancel_requested: false, retry_safe: true } as RenderEntry['job'],
  revision: 3, settings: { format: 'mp4_h264', quality: 'standard', resolution: 'sequence', captions: 'none', range_us: null },
  render_id: null, output: null, result: null,
})

describe('render retry state', () => {
  it('offers Retry only on failed, cancelled or interrupted renders with no request in flight', () => {
    for (const s of ['failed', 'cancelled', 'interrupted']) {
      expect(canRetry(s, false)).toBe(true)
      expect(canRetry(s, true)).toBe(false)
    }
    for (const s of ['queued', 'validating', 'scheduled', 'processing', 'completed']) expect(canRetry(s, false)).toBe(false)
  })

  it('a retry response updates the same entry: no new entry, the old error and progress replaced', () => {
    const list = [entry('a', 'completed'), entry('b', 'failed'), entry('c', 'cancelled')]
    const out = applyJob(list, { id: 'b', status: 'queued', progress: 0, attempt: 2, error_summary: null, current_step: null })
    expect(out).toHaveLength(3)
    expect(out.map((r) => r.job.id)).toEqual(['a', 'b', 'c'])
    expect(out[1]!.job).toMatchObject({ status: 'queued', progress: 0, attempt: 2, error_summary: null })
    expect(out[1]!.revision).toBe(3)
    expect(out[1]!.settings).toEqual(list[1]!.settings)
    expect(out[0]).toBe(list[0])
    expect(canRetry(out[1]!.job.status, false)).toBe(false)
  })

  it('progress events leave unspecified fields alone; an unknown job leaves the list unchanged', () => {
    const list = [entry('b', 'processing', 2)]
    const out = applyJob(list, { id: 'b', progress: 75, current_step: undefined })
    expect(out[0]!.job).toMatchObject({ progress: 75, current_step: 'Rendering', attempt: 2 })
    expect(applyJob(list, { id: 'zz', status: 'failed' })).toBe(list)
  })

  it('a second click before the first request answers is ignored', () => {
    const g = new RetryGate()
    expect(g.begin('b')).toBe(true)
    expect(g.begin('b')).toBe(false)
    expect(g.begin('c')).toBe(true)
    g.end('b')
    expect(g.has('b')).toBe(false)
    expect(g.begin('b')).toBe(true)
  })
})

describe('Export placement', () => {
  const page = readFileSync(fileURLToPath(new URL('../../pages/VideoStudio/VideoStudioPage.tsx', import.meta.url)), 'utf-8')
  it('the AI Assistant has Inspector, Analyze, Auto Edit, Captions and Audio, and no Export tab', () => {
    const tabs = page.slice(page.indexOf('<Tabs label="Assistant"'), page.indexOf(']} />', page.indexOf('<Tabs label="Assistant"')))
    expect([...tabs.matchAll(/label: '([^']+)'/g)].map((m) => m[1])).toEqual(['Inspector', 'Analyze', 'Auto Edit', 'Captions', 'Audio'])
    expect(page).not.toMatch(/tab === 'export'/)
  })
  it('the stage bar has the Original download and an Export button that opens the Export manager', () => {
    const bar = page.slice(page.indexOf('<div className="stage-bar video-stage-bar">'), page.indexOf('<div className="stage-canvas'))
    expect(bar).toMatch(/aria-label="Original"[^>]*>.*<span className="sa-label"> Original<\/span><\/a>/)
    expect(bar).toMatch(/aria-label="Export"[\s\S]*<Upload size=\{14\} \/><span className="sa-label"> Export<\/span><\/Button>/)
    expect(bar).toMatch(/<ExportManager /)
    expect(page.match(/<ExportManager /g)).toHaveLength(1)
  })
})

describe('deleting renders from the history', () => {
  const done = (id: string, size: number, removed = false): RenderEntry => ({ ...entry(id, 'completed'),
    output: { media_id: `m${id}`, filename: `${id}.mp4`, size_bytes: size, removed, url: '' } })

  it('only finished renders with no retry request open can be ticked', () => {
    for (const s of ['completed', 'failed', 'cancelled', 'interrupted']) {
      expect(canDelete(s, false)).toBe(true)
      expect(canDelete(s, true)).toBe(false)
    }
    for (const s of ['queued', 'validating', 'scheduled', 'processing']) expect(canDelete(s, false)).toBe(false)
  })

  it('the selection keeps list order and drops renders that started again or left the list', () => {
    const list = [done('a', 10), entry('b', 'failed'), entry('c', 'processing'), entry('d', 'cancelled')]
    const ticked = new Set(['d', 'c', 'a', 'gone', 'b'])
    expect(deletable(ticked, list, new Set())).toEqual(['a', 'b', 'd'])
    expect(deletable(ticked, list, new Set(['b']))).toEqual(['a', 'd'])            // b is being retried
    const retried = applyJob(list, { id: 'd', status: 'queued' })
    expect(deletable(ticked, retried, new Set())).toEqual(['a', 'b'])
  })

  it('the confirmation counts the exported files that will be deleted for good', () => {
    const list = [done('a', 2_000_000), done('b', 500_000), done('x', 9, true), entry('c', 'failed')]
    expect(deleteSummary(['a', 'b', 'x', 'c'], list)).toEqual({ renders: 4, files: 2, bytes: 2_500_000, names: ['a.mp4', 'b.mp4'] })
    expect(deleteSummary(['c'], list)).toEqual({ renders: 1, files: 0, bytes: 0, names: [] })
  })

  it('each render says whether it has a file in the Project column, and the confirmation names the files', () => {
    const src = readFileSync(fileURLToPath(new URL('./ExportManager.tsx', import.meta.url)), 'utf8')
    expect(src).toMatch(/File in the Project column:/)
    expect(src).toMatch(/No file was produced\./)
    expect(src).toMatch(/never produced a file'}, so nothing in the Project column is deleted/)
    expect(src).toMatch(/aria-label="Files to delete"/)
    expect(src).toMatch(/const name = `\$\{STATUS_LABEL\[j\.status\]/)
  })

  it('the Export manager has Select all, per-render checkboxes and a confirmed permanent delete', () => {
    const src = readFileSync(fileURLToPath(new URL('./ExportManager.tsx', import.meta.url)), 'utf8')
    expect(src).toMatch(/aria-label="Select all finished renders"/)
    expect(src).toMatch(/aria-label=\{`Select \$\{name\}`\}/)
    expect(src).toMatch(/Delete selected \(\{ticked\.length\}\)/)
    expect(src).toMatch(/aria-label="Confirm delete"/)
    expect(src).toMatch(/'Delete permanently'/)
    expect(src).toMatch(/api\.deleteRenders\(sequenceId, jobIds\)/)
  })
})

describe('the delete selection through a retry (the reducer the Export manager runs)', () => {
  // Replays what ExportManager dispatches, in order: ticks, the confirmation, retry() (retry, then
  // the answer's job), socket job updates, and load() after each end (list).
  const run = (s: Selection, ...acts: SelectionAction[]) => acts.reduce(selection, s)
  const ids = (s: Selection) => [...s.checked].sort()
  const lifecycle = (end: 'completed' | 'failed') => {
    const list0 = [entry('a', 'failed'), entry('b', 'cancelled'), entry('c', 'completed')]
    let s = run(NO_SELECTION, { type: 'toggle', id: 'a' }, { type: 'toggle', id: 'b' }, { type: 'confirm' })
    expect(ids(s)).toEqual(['a', 'b'])
    expect(s.confirming).toBe(true)
    // the owner retries a while it is ticked and the confirmation is open
    s = run(s, { type: 'retry', id: 'a' })
    expect(ids(s)).toEqual(['b'])                                        // really unticked
    expect(s.confirming).toBe(false)                                     // the confirmation closed
    s = run(s, { type: 'job', id: 'a', status: 'queued' })               // the retry answer
    let list = applyJob(list0, { id: 'a', status: 'queued' })
    s = run(s, { type: 'list', list })
    expect(deletable(s.checked, list, new Set())).toEqual(['b'])
    for (const st of ['validating', 'scheduled', 'processing'] as const) {        // socket updates while it runs
      list = applyJob(list, { id: 'a', status: st })
      s = run(s, { type: 'job', id: 'a', status: st }, { type: 'list', list })
      expect(ids(s)).toEqual(['b'])
      expect(s.confirming).toBe(false)
    }
    // it ends: the socket event, then load()
    list = applyJob(list, { id: 'a', status: end })
    s = run(s, { type: 'job', id: 'a', status: end }, { type: 'list', list })
    expect(ids(s)).toEqual(['b'])                                        // not ticked again
    expect(s.confirming).toBe(false)                                     // no confirmation comes back
    expect(deletable(s.checked, list, new Set())).toEqual(['b'])
    expect(canDelete(end, false)).toBe(true)                             // it can be ticked again...
    s = run(s, { type: 'toggle', id: 'a' })                              // ...only by a new tick
    expect(deletable(s.checked, list, new Set())).toEqual(['a', 'b'])
    expect(s.confirming).toBe(false)
  }
  it('selection → retry → queued/running → completed: the render is unticked for good', () => lifecycle('completed'))
  it('selection → retry → queued/running → failed: the render is unticked for good', () => lifecycle('failed'))

  it('a render started again from elsewhere (socket only, e.g. the Processing Queue) leaves the selection', () => {
    let s = run(NO_SELECTION, { type: 'set', ids: ['a', 'b'] }, { type: 'confirm' })
    s = run(s, { type: 'job', id: 'a', status: 'queued' })
    expect(ids(s)).toEqual(['b'])
    expect(s.confirming).toBe(false)
    s = run(s, { type: 'job', id: 'a', status: 'cancelled' })
    expect(ids(s)).toEqual(['b'])
  })

  it('a reloaded list drops renders that run again or left it, and keeps an open confirmation when nothing changed', () => {
    let s = run(NO_SELECTION, { type: 'set', ids: ['a', 'b', 'c'] }, { type: 'confirm' })
    const same = run(s, { type: 'list', list: [entry('a', 'failed'), entry('b', 'cancelled'), entry('c', 'completed')] })
    expect(same).toBe(s)                                                 // unchanged: still confirming
    s = run(s, { type: 'list', list: [entry('a', 'processing'), entry('b', 'cancelled')] })
    expect(ids(s)).toEqual(['b'])
    expect(s.confirming).toBe(false)
  })

  it('any change to the ticks closes the confirmation; a delete clears the selection', () => {
    const open = run(NO_SELECTION, { type: 'set', ids: ['a', 'b'] }, { type: 'confirm' })
    expect(run(open, { type: 'toggle', id: 'c' }).confirming).toBe(false)
    expect(run(open, { type: 'set', ids: [] }).confirming).toBe(false)
    expect(run(open, { type: 'cancel' }).confirming).toBe(false)
    expect(run(NO_SELECTION, { type: 'confirm' }).confirming).toBe(false)   // nothing ticked: no confirmation
    expect(run(open, { type: 'retry', id: 'z' })).toBe(open)               // an unticked render: nothing changes
    expect(run(open, { type: 'deleted' })).toEqual(NO_SELECTION)
  })

  it('ExportManager runs this reducer: retry and job updates dispatch into it', () => {
    const src = readFileSync(fileURLToPath(new URL('./ExportManager.tsx', import.meta.url)), 'utf8')
    expect(src).toMatch(/useReducer\(selection, NO_SELECTION\)/)
    expect(src).toMatch(/if \(!gate\.current\.begin\(id\)\) return\s+dispatch\(\{ type: 'retry', id \}\)/)
    expect(src).toMatch(/dispatch\(\{ type: 'job', id: j\.id, status: j\.status \}\)/)
    expect(src).toMatch(/dispatch\(\{ type: 'list', list: r\.renders \}\)/)
    expect(src).not.toMatch(/useState<Set<string>>/)                    // no second copy of the ticks
  })
})

describe('AI Assistant tabs', () => {
  it('stay on one row', () => {
    const css = readFileSync(fileURLToPath(new URL('../../styles/global.css', import.meta.url)), 'utf8')
    expect(css).toMatch(/\.assist \.tabs \{[^}]*flex-wrap: nowrap/)
    expect(css).not.toMatch(/\.assist \.tabs \{[^}]*flex-wrap: wrap/)
  })
})
