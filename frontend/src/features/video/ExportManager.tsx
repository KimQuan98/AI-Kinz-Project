import { Download, Film, RotateCw, Upload, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ModalDialog } from '../../components/Dialog'
import { Button, ProgressBar } from '../../components/ui'
import { ApiError, api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { CaptionMode, Fps, RenderEntry, RenderFormats, RenderSettings, Timeline } from '../../types/video'
import { sequenceEnd } from './commands'
import { ENDED, RetryGate, applyJob, canRetry } from './exportState'
import { parseTime, timecode } from './time'

// Render and export (PHASE3_PLAN §4.5, §4.7): a saved revision is rendered
// into the project's exports (video.render, heavy lane). The server checks
// every setting again; the form only offers what it accepts.
// The Export manager opens from the stage bar's Export button (not the AI
// Assistant): the render form beside the sequence's render history.

let formatsCache: Promise<RenderFormats> | null = null
function loadFormats() {
  formatsCache ??= api.renderFormats().catch((e) => { formatsCache = null; throw e })
  return formatsCache
}

const RES_LABEL = (r: 'sequence' | number) => (r === 'sequence' ? 'Same as the sequence' : `${r}p`)
const LOUD_LABEL: Record<string, string> = { sequence: 'As set in the mix', off: 'Off (no normalisation)', '-14': '−14 LUFS (streaming)',
  '-16': '−16 LUFS (podcasts, phones)', '-23': '−23 LUFS (broadcast)' }
const CAPTION_LABEL: Record<CaptionMode, string> = { burn: 'Burned into the picture', soft: 'As a subtitle track (can be turned off)', none: 'No captions' }
const QUALITY_LABEL: Record<string, string> = { high: 'High (larger file)', standard: 'Standard', small: 'Small (smaller file)' }

/** The render settings and the Render button (left side of the Export manager). */
function RenderForm({ doc, sequenceId, revision, saved, onStarted }: {
  doc: Timeline; sequenceId: string; revision: number; saved: boolean; onStarted: () => void
}) {
  const [formats, setFormats] = useState<RenderFormats | null>(null)
  const [loadErr, setLoadErr] = useState<string | null>(null)
  useEffect(() => { loadFormats().then(setFormats).catch((e) => setLoadErr(e instanceof Error ? e.message : String(e))) }, [])
  const hasCaptions = doc.tracks.some((t) => t.kind === 'caption' && !t.hidden && t.cues.length)
  const [s, setS] = useState<RenderSettings>({ format: 'mp4_h264', quality: 'standard', resolution: 'sequence',
    captions: hasCaptions ? 'burn' : 'none', loudness: 'sequence' })
  const [whole, setWhole] = useState(true)
  const fps: Fps = doc.settings.fps
  const end = sequenceEnd(doc)
  const [rin, setRin] = useState(timecode(0, fps))
  const [rout, setRout] = useState(timecode(end, fps))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [queued, setQueued] = useState(false)
  const fmt = formats?.formats.find((f) => f.id === s.format)
  const range = whole ? null : { in_us: parseTime(rin, fps), out_us: parseTime(rout, fps) }
  const rangeBad = !!range && (range.in_us == null || range.out_us == null || range.out_us <= range.in_us || range.in_us < 0 || range.out_us > end)
  const lengthUs = range && !rangeBad ? range.out_us! - range.in_us! : end
  const gifLong = s.format === 'gif' && formats && lengthUs > formats.gif.max_s * 1e6
  const pick = (format: string) => {
    const f = formats?.formats.find((x) => x.id === format)
    setS((o) => ({ ...o, format, quality: f?.qualities.length ? (o.quality ?? 'standard') : null,
      captions: f && o.captions && f.captions.includes(o.captions) ? o.captions : (f?.captions.includes('burn') && hasCaptions ? 'burn' : 'none') }))
  }
  const submit = async () => {
    setBusy(true); setErr(null); setQueued(false)
    const body: RenderSettings = { format: s.format, captions: s.captions ?? 'none', loudness: s.loudness ?? 'sequence' }
    if (fmt?.kind !== 'audio') body.resolution = s.resolution ?? 'sequence'
    if (fmt?.qualities.length && s.quality) body.quality = s.quality
    if (range && !rangeBad) body.range = { in_us: range.in_us!, out_us: range.out_us! }
    try {
      await api.startRender(sequenceId, revision, body)
      setQueued(true); onStarted()
    } catch (e) {
      const code = e instanceof ApiError ? String(e.body.code ?? '') : ''
      const hint = code === 'needs_analysis' ? ' Analyse the dialogue files (Audio tab, “Analyse”) and try again.'
        : code === 'media_removed' || code === 'media_missing' ? ' Restore the file or remove its clips, then try again.' : ''
      setErr((e instanceof Error ? e.message : String(e)) + hint)
    } finally { setBusy(false) }
  }
  return (
    <div className="render-new">
      <p className="small muted">Renders revision {revision} of this sequence from the original files into the project's exports.
        Rendering runs in the background; you can close this window and keep editing.</p>
      {loadErr && <p className="form-error" role="alert">{loadErr}</p>}
      {formats && (
        <div className="render-form">
          <label className="ci-field"><span>Format</span>
            <select className="select" value={s.format} onChange={(e) => pick(e.target.value)}>
              {formats.formats.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
            </select>
          </label>
          {!!fmt?.qualities.length && (
            <label className="ci-field"><span>Quality</span>
              <select className="select" value={s.quality ?? 'standard'} onChange={(e) => setS({ ...s, quality: e.target.value })}>
                {fmt.qualities.map((q) => <option key={q} value={q}>{QUALITY_LABEL[q] ?? q}</option>)}
              </select>
            </label>
          )}
          {fmt?.kind !== 'audio' && (
            <label className="ci-field"><span>Resolution</span>
              <select className="select" value={String(s.resolution ?? 'sequence')} disabled={s.format === 'gif'}
                onChange={(e) => setS({ ...s, resolution: e.target.value === 'sequence' ? 'sequence' : Number(e.target.value) })}>
                {formats.resolutions.map((r) => <option key={String(r)} value={String(r)}>{RES_LABEL(r)}</option>)}
              </select>
              <span className="small muted">{s.format === 'gif' ? `GIFs are at most ${formats.gif.max_px} px on the long side, ${formats.gif.fps} frames a second.`
                : `${doc.settings.width} × ${doc.settings.height} sequence; the shape is kept.`}</span>
            </label>
          )}
          {fmt && fmt.kind !== 'audio' && (
            <label className="ci-field"><span>Captions</span>
              <select className="select" value={s.captions ?? 'none'} onChange={(e) => setS({ ...s, captions: e.target.value as CaptionMode })}>
                {fmt.captions.map((c) => <option key={c} value={c} disabled={c !== 'none' && !hasCaptions}>{CAPTION_LABEL[c]}</option>)}
              </select>
            </label>
          )}
          {fmt && fmt.kind !== 'image' && (
            <label className="ci-field"><span>Loudness</span>
              <select className="select" value={s.loudness ?? 'sequence'} onChange={(e) => setS({ ...s, loudness: e.target.value })}>
                {formats.loudness.map((l) => <option key={l} value={l}>{LOUD_LABEL[l] ?? `${l} LUFS`}</option>)}
              </select>
            </label>
          )}
          <fieldset className="ci-times">
            <legend className="small muted">Range</legend>
            <label className="check-row"><input type="radio" name="rr" checked={whole} onChange={() => setWhole(true)} /> The whole sequence ({timecode(end, fps)})</label>
            <label className="check-row"><input type="radio" name="rr" checked={!whole} onChange={() => setWhole(false)} /> Part of it</label>
            {!whole && (
              <div className="rr-row">
                <label className="ci-field"><span>From</span><input className="input sm" value={rin} onChange={(e) => setRin(e.target.value)} /></label>
                <label className="ci-field"><span>To</span><input className="input sm" value={rout} onChange={(e) => setRout(e.target.value)} /></label>
              </div>
            )}
            {rangeBad && <span className="small form-error">Use h:mm:ss:ff times inside the sequence, the end after the start.</span>}
          </fieldset>
          {gifLong && <p className="form-error" role="alert">A GIF can be at most {formats.gif.max_s} seconds: choose part of the sequence.</p>}
        </div>
      )}
      {!saved && <p className="small muted" role="status">Saving… the render uses the saved revision.</p>}
      {err && <p className="form-error" role="alert">{err}</p>}
      {queued && !err && <p className="small muted" role="status">Render queued: follow it in the list.</p>}
      <div className="ci-actions">
        <Button variant="primary" disabled={!formats || busy || !saved || rangeBad || !!gifLong} onClick={() => void submit()}>
          <Film size={14} /> Render</Button>
      </div>
    </div>
  )
}

const FORMAT_LABEL: Record<string, string> = { mp4_h264: 'MP4 (H.264)', mp4_h265: 'MP4 (H.265)', webm_vp9: 'WebM (VP9)',
  mov_prores: 'MOV (ProRes 422)', m4a: 'M4A (AAC)', wav: 'WAV', mp3: 'MP3', gif: 'GIF' }
const STATUS_LABEL: Record<string, string> = { queued: 'Waiting', validating: 'Starting', scheduled: 'Waiting', processing: 'Rendering',
  completed: 'Done', failed: 'Failed', cancelled: 'Cancelled', interrupted: 'Interrupted (the app stopped)' }

function bytes(n: number | null | undefined) {
  if (!n) return ''
  return n > 1e9 ? `${(n / 1e9).toFixed(2)} GB` : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.round(n / 1e3)} kB`
}

/** The sequence's render history (newest first): one entry per render, a retry updates its entry. */
function RenderHistory({ fps, list, err, pending, onCancel, onRetry }: {
  fps: Timeline['settings']['fps']; list: RenderEntry[] | null; err: string | null; pending: ReadonlySet<string>
  onCancel: (id: string) => void; onRetry: (id: string) => void
}) {
  return (
    <>
      {err && <p className="form-error" role="alert">{err}</p>}
      {!list && !err && <p className="small muted">Loading…</p>}
      {list && !list.length && <p className="small muted">Nothing rendered yet.</p>}
      <ul className="render-list" aria-label="Render history">
        {(list ?? []).map((r) => {
          const j = r.job
          const live = !ENDED.includes(j.status)
          const busy = pending.has(j.id)
          const rng = r.settings.range_us
          return (
            <li key={j.id} className="render-row" data-status={j.status} data-job={j.id}>
              <div className="rr-info">
                <div className="rr-head">
                  <strong>{FORMAT_LABEL[r.settings.format] ?? r.settings.format}</strong>
                  <span className="small muted">rev {r.revision}{rng ? ` · ${timecode(rng[0], fps)}–${timecode(rng[1], fps)}` : ''}
                    {r.settings.quality ? ` · ${r.settings.quality}` : ''}{r.settings.resolution && r.settings.resolution !== 'sequence' ? ` · ${r.settings.resolution}p` : ''}
                    {r.settings.captions && r.settings.captions !== 'none' ? ` · captions ${r.settings.captions}` : ''}</span>
                </div>
                <div className="small rr-status" role="status">{STATUS_LABEL[j.status] ?? j.status}{live && j.current_step ? ` — ${j.current_step}` : ''}
                  {j.attempt > 1 && <span className="muted"> · attempt {j.attempt}</span>}
                  {j.status === 'completed' && r.result?.segments != null && ` · ${r.result.reused ?? 0} of ${r.result.segments} parts reused`}</div>
                {live && <ProgressBar value={j.progress} />}
                {(j.status === 'failed' || j.status === 'interrupted') && j.error_summary && <p className="small form-error">{j.error_summary}</p>}
              </div>
              <div className="ci-actions rr-actions">
                {live && <Button size="sm" onClick={() => onCancel(j.id)}><X size={13} /> Cancel</Button>}
                {(canRetry(j.status, false) || busy) &&
                  <Button size="sm" disabled={busy} aria-busy={busy || undefined} onClick={() => onRetry(j.id)}>
                    <RotateCw size={13} /> {busy ? 'Retrying…' : 'Retry'}</Button>}
                {j.status === 'completed' && r.output && !r.output.removed && (
                  <a className="btn sm" href={`${r.output.url}?download=1`}><Download size={13} /> {r.output.filename} {bytes(r.output.size_bytes)}</a>
                )}
                {r.output?.removed && <span className="small muted">The file was removed from the project.</span>}
              </div>
            </li>
          )
        })}
      </ul>
    </>
  )
}

/** Export manager: render settings and the render history of the open sequence, in one large dialog. */
export function ExportManager({ doc, sequenceId, sequenceName, revision, saved, onClose, onExported }: {
  doc: Timeline; sequenceId: string; sequenceName: string; revision: number; saved: boolean
  onClose: () => void; onExported?: () => void
}) {
  const [list, setList] = useState<RenderEntry[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const load = useCallback(() => {
    api.renders(sequenceId).then((r) => { setList(r.renders); setErr(null) }).catch((e) => setErr(e instanceof Error ? e.message : String(e)))
  }, [sequenceId])
  useEffect(() => { load() }, [load])
  const ids = useMemo(() => new Set((list ?? []).map((r) => r.job.id)), [list])
  useEffect(() => onJobUpdate((j) => {
    if (!ids.has(j.id)) return
    if (ENDED.includes(j.status)) { load(); if (j.status === 'completed') onExported?.(); return }
    setList((l) => l && applyJob(l, { id: j.id, status: j.status, progress: j.progress ?? undefined,
      current_step: j.current_step ?? undefined }))
  }), [ids, load, onExported])
  // Retry: one request per render at a time (the gate answers at once, before React re-renders), the
  // button disabled meanwhile; the server queues the same render again and refuses a second request.
  const gate = useRef(new RetryGate())
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set())
  const retry = async (id: string) => {
    if (!gate.current.begin(id)) return
    setPending((p) => new Set(p).add(id))
    try {
      const r = await api.retryJob(id)
      if (r.job) setList((l) => l && applyJob(l, r.job!))
      setErr(null)
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally {
      gate.current.end(id)
      setPending((p) => { const n = new Set(p); n.delete(id); return n })
      load()
    }
  }
  const cancel = async (id: string) => {
    try { await api.cancelJob(id) } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
    load()
  }
  return (
    <ModalDialog label="Export" onEscape={onClose} className="export-manager" initial=".render-new select">
      <div className="em-head">
        <h2><Upload size={18} /> Export</h2>
        <span className="small muted em-sub">{sequenceName} · revision {revision}</span>
        <Button size="sm" icon aria-label="Close export" title="Close" onClick={onClose}><X size={16} /></Button>
      </div>
      <div className="em-body">
        <section className="em-new" aria-label="New render">
          <h3 className="meta-title">New render</h3>
          <RenderForm doc={doc} sequenceId={sequenceId} revision={revision} saved={saved} onStarted={load} />
        </section>
        <section className="em-history" aria-label="Renders of this sequence">
          <h3 className="meta-title">Renders of this sequence</h3>
          <p className="small muted">Exports go into this project's media, named after the sequence and revision.</p>
          <RenderHistory fps={doc.settings.fps} list={list} err={err} pending={pending}
            onCancel={(id) => void cancel(id)} onRetry={(id) => void retry(id)} />
        </section>
      </div>
    </ModalDialog>
  )
}
