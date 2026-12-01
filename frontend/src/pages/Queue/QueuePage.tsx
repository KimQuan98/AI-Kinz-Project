import { ListChecks, RotateCcw, Square } from 'lucide-react'
import { useEffect, useState } from 'react'
import { EmptyState, ErrorState, LoadingRows } from '../../components/states'
import { Button, Card, JobBadge, PageHeading, ProgressBar, Tabs } from '../../components/ui'
import { timeAgo } from '../../lib/format'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { Job, JobStatus } from '../../types/api'

type Filter = 'all' | 'queued' | 'processing' | 'completed' | 'failed'
const GROUP: Record<Filter, JobStatus[]> = {
  all: [],
  queued: ['queued'],
  processing: ['validating', 'scheduled', 'processing'],
  completed: ['completed'],
  failed: ['failed', 'cancelled', 'interrupted'],
}
const ACTIVE: JobStatus[] = ['queued', 'validating', 'scheduled', 'processing']
const RETRYABLE: JobStatus[] = ['failed', 'cancelled', 'interrupted']

export default function QueuePage() {
  const [filter, setFilter] = useState<Filter>('all')
  const [busy, setBusy] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const jobs = useAsync(() => api.jobs(), [])

  // live updates from Socket.IO (studio:job), merged into the list
  const setJobs = jobs.setData
  useEffect(() => onJobUpdate((j) => {
    setJobs((d) => {
      if (!d) return d
      const exists = d.jobs.some((x) => x.id === j.id)
      return { jobs: exists ? d.jobs.map((x) => (x.id === j.id ? j : x)) : [j, ...d.jobs] }
    })
  }), [setJobs])

  const all = jobs.data?.jobs ?? []
  const shown = filter === 'all' ? all : all.filter((j) => GROUP[filter].includes(j.status))
  const count = (f: Filter) => (f === 'all' ? all.length : all.filter((j) => GROUP[f].includes(j.status)).length)

  async function act(job: Job, kind: 'cancel' | 'retry') {
    setBusy(job.id); setActionError(null)
    try {
      if (kind === 'cancel') await api.cancelJob(job.id)
      else await api.retryJob(job.id)
      jobs.reload()
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e))
    } finally { setBusy(null) }
  }

  return (
    <div className="page">
      <PageHeading title="Processing Queue" subtitle="Studio jobs are saved to disk, so they survive restarts. Interrupted jobs are never re-run automatically." />
      <Card>
        <Tabs label="Job status" value={filter} onChange={setFilter} tabs={[
          { id: 'all', label: 'All', count: count('all') },
          { id: 'queued', label: 'Queued', count: count('queued') },
          { id: 'processing', label: 'Processing', count: count('processing') },
          { id: 'completed', label: 'Completed', count: count('completed') },
          { id: 'failed', label: 'Failed / stopped', count: count('failed') },
        ]} />
        {actionError && <p className="form-error" role="alert" style={{ marginTop: 12 }}>{actionError}</p>}
        <div style={{ marginTop: 8 }}>
          {jobs.loading ? <LoadingRows rows={4} />
            : jobs.error ? <ErrorState message={jobs.error} onRetry={jobs.reload} />
            : shown.length === 0 ? (
              <EmptyState icon={<ListChecks size={22} />} title={all.length ? 'Nothing in this view' : 'No Studio jobs yet'}>
                {all.length ? 'Choose another tab to see other jobs.'
                  : 'Image and video processing jobs start in Phases 2 and 3. Batch jobs from the original app are managed in its Edit tab.'}
              </EmptyState>
            ) : shown.map((j) => (
              <div key={j.id} className="job-row">
                <span className="activity-icon"><ListChecks size={16} /></span>
                <div>
                  <strong>{j.type}</strong>
                  <div className="small muted">
                    {j.current_step ?? '—'} · attempt {j.attempt} · {timeAgo(j.created_at)}
                  </div>
                  {j.error_summary && <div className="small" style={{ color: 'var(--error)' }}>{j.error_summary}</div>}
                </div>
                <div className="job-progress" style={{ display: 'grid', gap: 4 }}>
                  <ProgressBar value={j.progress} tone={j.status === 'completed' ? 'ok' : RETRYABLE.includes(j.status) ? 'err' : undefined} />
                  <span className="small muted">{Math.round(j.progress)}%</span>
                </div>
                <JobBadge status={j.status} />
                <div style={{ display: 'flex', gap: 6 }}>
                  {ACTIVE.includes(j.status) && (
                    <Button size="sm" variant="danger" disabled={busy === j.id || j.cancel_requested} onClick={() => act(j, 'cancel')}>
                      <Square size={13} /> {j.cancel_requested ? 'Cancelling…' : 'Cancel'}
                    </Button>
                  )}
                  {RETRYABLE.includes(j.status) && j.retry_safe && (
                    <Button size="sm" disabled={busy === j.id} onClick={() => act(j, 'retry')}><RotateCcw size={13} /> Retry</Button>
                  )}
                </div>
              </div>
            ))}
        </div>
      </Card>
    </div>
  )
}
