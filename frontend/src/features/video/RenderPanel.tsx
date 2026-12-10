import { Download, Film, RotateCw, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { ModalDialog } from '../../components/Dialog'
import { Button, ProgressBar } from '../../components/ui'
import { ApiError, api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { CaptionMode, Fps, RenderEntry, RenderFormats, RenderSettings, Timeline } from '../../types/video'
import { sequenceEnd } from './commands'
import { parseTime, timecode } from './time'

// Render and export (PHASE3_PLAN §4.5, §4.7): a saved revision is rendered
// into the project's exports (video.render, heavy lane). The server checks
// every setting again; this dialog only offers what it accepts.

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
const ENDED = ['completed', 'failed', 'cancelled', 'interrupted']

export function RenderDialog({ doc, sequenceId, revision, saved, onClose, onStarted }: {
  doc: Timeline; sequenceId: string; revision: number; saved: boolean; onClose: () => void; onStarted: () => void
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
    setBusy(true); setErr(null)
    const body: RenderSettings = { format: s.format, captions: s.captions ?? 'none', loudness: s.loudness ?? 'sequence' }
    if (fmt?.kind !== 'audio') body.resolution = s.resolution ?? 'sequence'
    if (fmt?.qualities.length && s.quality) body.quality = s.quality
    if (range && !rangeBad) body.range = { in_us: range.in_us!, out_us: range.out_us! }
    try {
      await api.startRender(sequenceId, revision, body)
      onStarted(); onClose()
    } catch (e) {
      const code = e instanceof ApiError ? String(e.body.code ?? '') : ''
      const hint = code === 'needs_analysis' ? ' Analyse the dialogue files (Audio tab, “Analyse”) and try again.'
        : code === 'media_removed' || code === 'media_missing' ? ' Restore the file or remove its clips, then try again.' : ''
      setErr((e instanceof Error ? e.message : String(e)) + hint)
    } finally { setBusy(false) }
  }
  return (
    <ModalDialog label="Render" onEscape={onClose} className="render-dialog" initial="select">
      <h2><Film size={18} /> Render</h2>
      <p className="small muted">Renders revision {revision} of this sequence from the original files into the project's exports.
        Rendering runs in the background; you can keep editing.</p>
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
      <div className="dialog-actions">
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" disabled={!formats || busy || !saved || rangeBad || !!gifLong} onClick={() => void submit()}>Render</Button>
      </div>
    </ModalDialog>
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

/** The Export tab: Render… and the sequence's render history (newest first). */
export function RenderPanel({ doc, sequenceId, revision, saved, onExported }: {
  doc: Timeline; sequenceId: string; revision: number; saved: boolean; onExported?: () => void
}) {
  const [open, setOpen] = useState(false)
  const [list, setList] = useState<RenderEntry[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const load = useCallback(() => {
    api.renders(sequenceId).then((r) => { setList(r.renders); setErr(null) }).catch((e) => setErr(e instanceof Error ? e.message : String(e)))
  }, [sequenceId])
  const [lastSeq, setLastSeq] = useState(sequenceId)
  if (lastSeq !== sequenceId) { setLastSeq(sequenceId); setList(null) }
  useEffect(() => { load() }, [load])
  const ids = useMemo(() => new Set((list ?? []).map((r) => r.job.id)), [list])
  useEffect(() => onJobUpdate((j) => {
    if (!ids.has(j.id)) return
    if (ENDED.includes(j.status)) { load(); if (j.status === 'completed') onExported?.(); return }
    setList((l) => l && l.map((r) => (r.job.id === j.id ? { ...r, job: { ...r.job, status: j.status, progress: j.progress ?? r.job.progress,
      current_step: j.current_step ?? r.job.current_step } } : r)))
  }), [ids, load, onExported])
  const act = async (f: () => Promise<unknown>) => { try { await f() } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } load() }
  const fps = doc.settings.fps
  return (
    <div className="render-panel">
      <div className="ci-actions">
        <Button variant="primary" onClick={() => setOpen(true)}><Film size={14} /> Render…</Button>
      </div>
      <p className="small muted">Exports go into this project's media, named after the sequence and revision.</p>
      {err && <p className="form-error" role="alert">{err}</p>}
      <h4 className="meta-title">Renders of this sequence</h4>
      {list && !list.length && <p className="small muted">Nothing rendered yet.</p>}
      <ul className="render-list" aria-label="Render history">
        {(list ?? []).map((r) => {
          const j = r.job
          const live = !ENDED.includes(j.status)
          const rng = r.settings.range_us
          return (
            <li key={j.id} className="render-row" data-status={j.status}>
              <div className="rr-head">
                <strong>{FORMAT_LABEL[r.settings.format] ?? r.settings.format}</strong>
                <span className="small muted">rev {r.revision}{rng ? ` · ${timecode(rng[0], fps)}–${timecode(rng[1], fps)}` : ''}
                  {r.settings.quality ? ` · ${r.settings.quality}` : ''}{r.settings.captions && r.settings.captions !== 'none' ? ` · captions ${r.settings.captions}` : ''}</span>
              </div>
              <div className="small">{STATUS_LABEL[j.status] ?? j.status}{live && j.current_step ? ` — ${j.current_step}` : ''}
                {j.status === 'completed' && r.result?.segments != null && ` · ${r.result.reused ?? 0} of ${r.result.segments} parts reused`}</div>
              {live && <ProgressBar value={j.progress} />}
              {(j.status === 'failed' || j.status === 'interrupted') && j.error_summary && <p className="small form-error">{j.error_summary}</p>}
              <div className="ci-actions">
                {live && <Button size="sm" onClick={() => void act(() => api.cancelJob(j.id))}><X size={13} /> Cancel</Button>}
                {(j.status === 'failed' || j.status === 'interrupted' || j.status === 'cancelled') &&
                  <Button size="sm" onClick={() => void act(() => api.retryJob(j.id))}><RotateCw size={13} /> Retry</Button>}
                {j.status === 'completed' && r.output && !r.output.removed && (
                  <a className="btn sm" href={`${r.output.url}?download=1`}><Download size={13} /> {r.output.filename} {bytes(r.output.size_bytes)}</a>
                )}
                {r.output?.removed && <span className="small muted">The file was removed from the project.</span>}
              </div>
            </li>
          )
        })}
      </ul>
      {open && <RenderDialog doc={doc} sequenceId={sequenceId} revision={revision} saved={saved} onClose={() => setOpen(false)} onStarted={load} />}
    </div>
  )
}
