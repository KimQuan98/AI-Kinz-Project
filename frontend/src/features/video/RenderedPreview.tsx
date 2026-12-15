import { Clapperboard, RefreshCw, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { EmptyState } from '../../components/states'
import { Button, ProgressBar } from '../../components/ui'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { Fps, PreviewResult } from '../../types/video'
import { timecode } from './time'

// Rendered preview (PHASE3_PLAN §4.6): the real result of a saved revision —
// every track, transition, effect, transform, the audio mix and burned-in
// captions — rendered on this computer by the same compiler as the export
// (video.preview, light lane), at 540 lines from the preview copies. It is
// kept apart from Quick preview, which plays the files live in the browser.

interface Run { jobId: string; status: string; progress: number; step: string | null; error: string | null }
interface Kept { run: Run | null; result: PreviewResult | null }

// Per sequence, for this page's lifetime: switching viewers keeps the last preview.
const kept = new Map<string, Kept>()

const ENDED = ['completed', 'failed', 'cancelled', 'interrupted']

export function RenderedPreview({ sequenceId, revision, saved, fps, playheadUs }: {
  sequenceId: string; revision: number; saved: boolean; fps: Fps; playheadUs: number
}) {
  const [st, setSt] = useState<Kept>(() => kept.get(sequenceId) ?? { run: null, result: null })
  const update = useCallback((f: (k: Kept) => Kept) => setSt((k) => { const n = f(k); kept.set(sequenceId, n); return n }), [sequenceId])
  const [lastSeq, setLastSeq] = useState(sequenceId)
  if (lastSeq !== sequenceId) { setLastSeq(sequenceId); setSt(kept.get(sequenceId) ?? { run: null, result: null }) }
  const jobId = st.run && !ENDED.includes(st.run.status) ? st.run.jobId : null

  const finish = useCallback(async (id: string) => {
    try {
      const { job } = await api.job(id)
      if (job.status === 'completed' && job.result) update(() => ({ run: null, result: job.result as unknown as PreviewResult }))
      else update((k) => ({ ...k, run: { jobId: id, status: job.status, progress: job.progress, step: job.current_step, error: job.error_summary ?? job.status } }))
    } catch (e) {
      update((k) => ({ ...k, run: { jobId: id, status: 'failed', progress: 0, step: null, error: e instanceof Error ? e.message : String(e) } }))
    }
  }, [update])

  // Progress from the job socket; a slow poll as a fallback (a missed message must not leave it spinning).
  useEffect(() => {
    if (!jobId) return
    const off = onJobUpdate((j) => {
      if (j.id !== jobId) return
      if (ENDED.includes(j.status)) void finish(jobId)
      else update((k) => ({ ...k, run: { jobId, status: j.status, progress: j.progress ?? 0, step: j.current_step ?? null, error: null } }))
    })
    const t = window.setInterval(() => {
      api.job(jobId).then(({ job }) => {
        if (ENDED.includes(job.status)) void finish(jobId)
        else update((k) => ({ ...k, run: { jobId, status: job.status, progress: job.progress, step: job.current_step, error: null } }))
      }).catch(() => { /* the socket may still deliver it */ })
    }, 3000)
    return () => { off(); window.clearInterval(t) }
  }, [jobId, finish, update])

  const start = async () => {
    try {
      const r = await api.startPreview(sequenceId, revision)
      update((k) => ({ ...k, run: { jobId: r.job_id, status: r.job.status, progress: r.job.progress ?? 0, step: null, error: null } }))
    } catch (e) {
      update((k) => ({ ...k, run: { jobId: '', status: 'failed', progress: 0, step: null, error: e instanceof Error ? e.message : String(e) } }))
    }
  }
  const cancel = async () => { if (jobId) { try { await api.cancelJob(jobId) } catch { /* already ended */ } void finish(jobId) } }

  // Open the preview at the playhead.
  const video = useRef<HTMLVideoElement>(null)
  const res = st.result
  const atUs = res ? Math.max(0, playheadUs - Math.round(res.range[0] * 1e6 * fps.den / fps.num)) : 0
  const onMeta = () => { if (video.current && atUs > 0 && atUs < (res?.duration_us ?? 0)) video.current.currentTime = atUs / 1e6 }

  const running = !!jobId
  const stale = res && res.revision !== revision
  return (
    <div className="viewer-col rendered-preview" data-testid="rendered-preview">
      <div className="rp-bar">
        <span className="viewer-label"><Clapperboard size={13} /> Rendered preview</span>
        {res && <span className="small muted">Revision {res.revision} · {res.width}×{res.height} · {timecode(res.duration_us, fps)}
          {res.segments != null && ` · ${res.rendered ?? 0} of ${res.segments} part${res.segments === 1 ? '' : 's'} rendered, ${res.reused ?? 0} reused`}</span>}
        {running ? (
          <Button size="sm" onClick={() => void cancel()}><X size={13} /> Cancel</Button>
        ) : (
          <Button size="sm" variant={res && !stale ? 'default' : 'primary'} disabled={!saved}
            title={saved ? undefined : 'Saving… the preview renders the saved revision.'} onClick={() => void start()}>
            <RefreshCw size={13} /> {res ? 'Render again' : 'Render preview'}
          </Button>
        )}
      </div>
      {stale && !running && (
        <div className="notice" role="status">The timeline changed after this preview (revision {res!.revision}, now {revision}).
          Render again to see the changes; only the changed parts are rendered.</div>
      )}
      {running && (
        <div className="rp-progress" aria-live="polite">
          <span className="small">{st.run!.status === 'queued' ? 'Waiting for the renderer…' : `${st.run!.step ?? 'Rendering'} — ${Math.round(st.run!.progress)} %`}</span>
          <ProgressBar value={st.run!.progress} label="Rendered preview progress" />
        </div>
      )}
      {st.run?.error && !running && <p className="form-error" role="alert">The preview did not finish: {st.run.error}</p>}
      {res ? (
        <video ref={video} key={res.key} className="rp-video" src={res.url} controls preload="metadata" onLoadedMetadata={onMeta}
          data-testid="rendered-video" />
      ) : !running && (
        <EmptyState icon={<Clapperboard size={22} />} title="See the exact result">
          Rendered preview shows exactly what the export will contain: every track, transition, look, crop and transform,
          the audio mix and burned-in captions, rendered on this computer from the saved timeline. Only the parts you
          change are rendered again.
        </EmptyState>
      )}
    </div>
  )
}
