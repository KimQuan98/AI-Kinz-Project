import { RotateCcw, X } from 'lucide-react'
import { useState } from 'react'
import { Button, JobBadge, ProgressBar } from '../../components/ui'
import { api } from '../../services/api'
import type { Job } from '../../types/api'

const ACTIVE = new Set(['queued', 'validating', 'scheduled', 'processing'])

/** Progress, cancel and retry for this image's edit jobs. */
export function EditJobs({ jobs, onChanged, onTrack }: {
  jobs: Job[]; onChanged: () => void; onTrack: (j: Job) => void
}) {
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  if (jobs.length === 0) return null

  async function act(j: Job, what: 'cancel' | 'retry') {
    setBusy(j.id)
    setError(null)
    try {
      if (what === 'cancel') await api.cancelJob(j.id)
      else {
        const r = await api.retryJob(j.id)
        onTrack({ ...j, id: r.job_id, status: 'queued', progress: 0, current_step: null, error_summary: null })
      }
      onChanged()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div style={{ display: 'grid', gap: 8 }} aria-live="polite">
      {jobs.map((j) => (
        <div key={j.id} className="edit-job">
          <div className="edit-job-head">
            <strong className="small">{j.type === 'image.export' ? 'Export' : 'Edit'}</strong>
            <JobBadge status={j.status} />
            <span className="small muted" style={{ flex: 1, minWidth: 0 }}>
              {ACTIVE.has(j.status) ? (j.current_step ?? 'Waiting to start') : j.error_summary}
            </span>
            {ACTIVE.has(j.status) && !j.cancel_requested && (
              <Button size="sm" variant="ghost" disabled={busy === j.id} onClick={() => void act(j, 'cancel')}>
                <X size={13} /> Cancel
              </Button>
            )}
            {(j.status === 'failed' || j.status === 'interrupted') && (
              <Button size="sm" disabled={busy === j.id} onClick={() => void act(j, 'retry')}><RotateCcw size={13} /> Retry</Button>
            )}
          </div>
          {ACTIVE.has(j.status) && <ProgressBar value={j.progress} label={`${j.type === 'image.export' ? 'Export' : 'Edit'} progress`} />}
        </div>
      ))}
      {error && <div className="form-error" role="alert">{error}</div>}
    </div>
  )
}
