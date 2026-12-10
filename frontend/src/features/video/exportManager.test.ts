import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { RenderEntry } from '../../types/video'
import { RetryGate, applyJob, canRetry } from './exportState'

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
