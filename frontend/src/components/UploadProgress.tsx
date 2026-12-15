import { Loader2, X } from 'lucide-react'
import { formatBytes } from '../lib/format'
import { Button, ProgressBar } from './ui'

export interface UploadState {
  name: string
  index: number            // 1-based position in this batch
  count: number
  loaded: number
  total: number
  checking: boolean        // every byte sent; the server is validating the file
  startedAt: number        // performance.now() when this file started
  updatedAt: number        // performance.now() at the latest progress event
}

function eta(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return ''
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))} s left`
  return `${Math.round(seconds / 60)} min left`
}

/**
 * Real upload progress: bytes actually sent (from the browser), then a
 * separate "checking" step while the server validates the file — that step
 * has no percentage because the server does not report one.
 */
export function UploadProgress({ state, onCancel }: { state: UploadState; onCancel: () => void }) {
  const pct = state.total > 0 ? (state.loaded / state.total) * 100 : 0
  const elapsed = (state.updatedAt - state.startedAt) / 1000
  const rate = elapsed > 0.5 ? state.loaded / elapsed : 0
  const left = rate > 0 ? (state.total - state.loaded) / rate : NaN
  return (
    <div className="upload-progress" role="status" aria-live="polite">
      <div className="upload-progress-head">
        <strong title={state.name}>{state.name}</strong>
        <Button variant="ghost" size="sm" icon aria-label="Cancel upload" title="Cancel upload" onClick={onCancel}
          disabled={state.checking}>
          <X size={14} />
        </Button>
      </div>
      {state.checking ? (
        <>
          <ProgressBar value={100} tone="ok" label={`Checking ${state.name}`} />
          <span className="small muted upload-progress-line">
            <Loader2 size={12} className="spin" /> Uploaded. Checking the file…
          </span>
        </>
      ) : (
        <>
          <ProgressBar value={pct} label={`Uploading ${state.name}`} />
          <span className="small muted upload-progress-line">
            {Math.floor(pct)}% · {formatBytes(state.loaded)} of {formatBytes(state.total)}
            {rate > 0 && ` · ${formatBytes(Math.round(rate))}/s · ${eta(left)}`}
          </span>
        </>
      )}
      {state.count > 1 && <span className="small muted">File {state.index} of {state.count}</span>}
    </div>
  )
}
