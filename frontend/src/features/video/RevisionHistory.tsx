import { History, Pin } from 'lucide-react'
import { useState } from 'react'
import { ErrorState, LoadingRows } from '../../components/states'
import { Button } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { timeAgo } from '../../lib/format'
import { api } from '../../services/api'
import type { RevisionInfo } from '../../types/video'
import { TAB_ID } from './useSequence'

const REASON: Record<RevisionInfo['reason'], string> = {
  create: 'Created', autosave: 'Autosave', manual: 'Saved', plan: 'Auto Edit applied',
  restore: 'Restored', duplicate: 'Duplicated', keep_mine: 'Kept this tab’s version',
}

/** Saved history of a sequence. Restoring writes a new revision; nothing is lost. */
export function RevisionHistory({ sequenceId, current, refreshKey, canRestore, onRestored }: {
  sequenceId: string
  current: number
  refreshKey: number
  /** False while this tab has unsaved changes (restore would discard them). */
  canRestore: boolean
  onRestored: () => void
}) {
  const list = useAsync(() => api.revisions(sequenceId), [sequenceId, refreshKey])
  const [busy, setBusy] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function restore(rev: number) {
    setBusy(rev); setError(null)
    try {
      await api.restoreRevision(sequenceId, rev, current, TAB_ID)
      onRestored()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  if (list.loading && !list.data) return <LoadingRows rows={3} height={36} />
  if (list.error) return <ErrorState message={list.error} onRetry={list.reload} />
  return (
    <div className="rev-list">
      <h4><History size={14} /> History</h4>
      {error && <p className="form-error" role="alert">{error}</p>}
      <ul>
        {(list.data?.revisions ?? []).map((r) => (
          <li key={r.revision} className={r.revision === current ? 'current' : ''}>
            <span className="rev-main">
              <strong>{r.label ?? REASON[r.reason]}</strong>
              <span className="small muted">rev {r.revision} · {timeAgo(r.created_at)}</span>
            </span>
            {r.pinned && <Pin size={12} aria-label="Kept permanently" />}
            {r.revision === current ? <span className="badge ok">Current</span>
              : <Button size="sm" variant="ghost" disabled={busy !== null || !canRestore}
                title={canRestore ? 'Make this the current version' : 'Wait until your changes are saved'}
                onClick={() => restore(r.revision)}>
                {busy === r.revision ? 'Restoring…' : 'Restore'}
              </Button>}
          </li>
        ))}
      </ul>
      <p className="small muted">Autosaves are thinned out over time; saved, restored and created versions are kept.</p>
    </div>
  )
}
