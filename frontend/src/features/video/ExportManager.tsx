import { Download, Film, RotateCw, Trash2, Upload, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react'
import { ModalDialog } from '../../components/Dialog'
import { Button, ProgressBar } from '../../components/ui'
import { ApiError, api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { CaptionMode, Fps, RenderEntry, RenderFormats, RenderSettings, Timeline } from '../../types/video'
import { sequenceEnd } from './commands'
import { ENDED, RetryGate, applyJob, canDelete, canRetry, deletable, deleteSummary, hasFile, NO_SELECTION, selection } from './exportState'
import type { Selection, SelectionAction } from './exportState'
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
  doc: Timeline; sequenceId: string; revision: number; saved: boolean; onStarted: (format: string) => void
}) {
  const [formats, setFormats] = useState<RenderFormats | null>(null)
  const [loadErr, setLoadErr] = useState<string | null>(null)
  useEffect(() => { loadFormats().then(setFormats).catch((e) => setLoadErr(e instanceof Error ? e.message : String(e))) }, [])
  // The dialog asks for the focus on the format (ModalDialog initial), but the form appears only once the formats
  // have loaded, after the dialog took the focus (its close button). Move it to the format then, unless the user
  // has already moved it (M8 S6, K3).
  const formatRef = useRef<HTMLSelectElement>(null)
  const placed = useRef(false)
  useEffect(() => {
    if (!formats || placed.current || !formatRef.current) return
    placed.current = true
    const dlg = formatRef.current.closest('[role=dialog]')
    const a = document.activeElement
    if (dlg && (!a || a === document.body || a === dlg || (a instanceof HTMLElement && a.getAttribute('aria-label') === 'Close export'))) {
      formatRef.current.focus()
    }
  }, [formats])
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
      setQueued(true); onStarted(body.format)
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
            <select ref={formatRef} className="select" value={s.format} onChange={(e) => pick(e.target.value)}>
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
            {rangeBad && <span className="small form-error" role="status">This part is not valid: use h:mm:ss:ff times inside the sequence, with the end after the start.</span>}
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
/** The render as a person names it: “WAV render, revision 2”. */
const renderName = (r: RenderEntry) => `${FORMAT_LABEL[r.settings.format] ?? r.settings.format} render, revision ${r.revision}`
const STATUS_LABEL: Record<string, string> = { queued: 'Waiting', validating: 'Starting', scheduled: 'Waiting', processing: 'Rendering',
  completed: 'Done', failed: 'Failed', cancelled: 'Cancelled', interrupted: 'Interrupted (the app stopped)' }

function bytes(n: number | null | undefined) {
  if (!n) return ''
  return n > 1e9 ? `${(n / 1e9).toFixed(2)} GB` : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.round(n / 1e3)} kB`
}

/** Select all / Delete selected above the history, and the confirmation (the files are deleted for good). */
function DeleteBar({ list, pending, sel, dispatch, onDelete }: {
  list: RenderEntry[]; pending: ReadonlySet<string>; sel: Selection
  dispatch: (a: SelectionAction) => void; onDelete: (ids: string[]) => Promise<boolean>
}) {
  const allRef = useRef<HTMLInputElement>(null)
  const confirmRef = useRef<HTMLDivElement>(null)
  const can = list.filter((r) => canDelete(r.job.status, pending.has(r.job.id))).map((r) => r.job.id)
  const ticked = deletable(sel.checked, list, pending)
  const state = ticked.length === 0 ? 'none' : ticked.length === can.length ? 'all' : 'some'
  // The confirmation belongs to the selection it was opened for: any change to the ticks closes it (selection()).
  const confirming = sel.confirming && ticked.length > 0
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (allRef.current) allRef.current.indeterminate = state === 'some' })
  useEffect(() => { if (confirming) confirmRef.current?.querySelector<HTMLButtonElement>('.btn.danger')?.focus() }, [confirming])
  if (!can.length) return null
  const sum = deleteSummary(ticked, list)
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`
  return (
    <div className="rh-bulk">
      <div className="rh-tools">
        <label className="cap-check-all">
          <input ref={allRef} type="checkbox" checked={state === 'all'} aria-label="Select all finished renders"
            onChange={() => dispatch({ type: 'set', ids: state === 'all' ? [] : can })} />
          Select all
        </label>
        <span className="small muted" aria-live="polite">{ticked.length ? `${ticked.length} selected` : ''}</span>
        {ticked.length > 0 && !confirming && <>
          <Button size="sm" onClick={() => dispatch({ type: 'set', ids: [] })}>Clear</Button>
          <Button size="sm" variant="danger" onClick={() => dispatch({ type: 'confirm' })}>
            <Trash2 size={12} /> Delete selected ({ticked.length})</Button>
        </>}
      </div>
      {confirming && (
        <div className="rh-confirm" role="group" aria-label="Confirm delete" ref={confirmRef}>
          <p className="small">
            Delete {plural(sum.renders, 'render')} from this list?
            {sum.files ? ` ${plural(sum.files, 'exported file')}${sum.bytes ? ` (${bytes(sum.bytes)})` : ''} will be deleted permanently from the project. This cannot be undone.`
              : ` ${sum.renders === 1 ? 'This render never produced a file' : 'These renders never produced a file'}, so nothing in the Project column is deleted.`}
          </p>
          {sum.files > 0 && <ul className="small rh-files" aria-label="Files to delete">{sum.names.map((n, i) => <li key={i}>{n}</li>)}</ul>}
          <div className="ci-actions">
            <Button size="sm" disabled={busy} onClick={() => dispatch({ type: 'cancel' })}>Cancel</Button>
            <Button size="sm" variant="danger" disabled={busy} aria-busy={busy || undefined}
              onClick={() => { setBusy(true); void onDelete(ticked).then(() => setBusy(false)) }}>
              <Trash2 size={12} /> {busy ? 'Deleting…' : sum.files ? 'Delete permanently' : 'Delete'}</Button>
          </div>
        </div>
      )}
    </div>
  )
}

/** The sequence's render history (newest first): one entry per render, a retry updates its entry. */
function RenderHistory({ fps, list, err, pending, checked, onCheck, onCancel, onRetry }: {
  fps: Timeline['settings']['fps']; list: RenderEntry[] | null; err: string | null; pending: ReadonlySet<string>
  checked: ReadonlySet<string>; onCheck: (id: string) => void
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
          const name = `${STATUS_LABEL[j.status] ?? j.status} ${FORMAT_LABEL[r.settings.format] ?? r.settings.format} render, revision ${r.revision}`
          return (
            <li key={j.id} className="render-row" data-status={j.status} data-job={j.id}>
              <input type="checkbox" className="cue-check rr-check" aria-label={`Select ${name}`}
                checked={checked.has(j.id) && canDelete(j.status, busy)} disabled={!canDelete(j.status, busy)}
                title={canDelete(j.status, busy) ? undefined : 'Cancel it or let it finish before deleting'}
                onChange={() => onCheck(j.id)} />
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
                {live && <ProgressBar value={j.progress} label={`Progress: ${name}`} />}
                {(j.status === 'failed' || j.status === 'interrupted') && j.error_summary && <p className="small form-error" role="status">{j.error_summary}</p>}
                {hasFile(r) && <div className="small rr-file">File in the Project column: <strong>{r.output?.filename}</strong></div>}
                {!live && !r.output && <div className="small muted rr-file">No file was produced.</div>}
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
export function ExportManager({ doc, sequenceId, sequenceName, revision, saved, onClose, onExported, announce }: {
  doc: Timeline; sequenceId: string; sequenceName: string; revision: number; saved: boolean
  onClose: () => void; onExported?: () => void
  /** M8 S6 (K8): the page's live regions; a render's start, end and deletion are said there, naming the render. */
  announce?: (text: string, assertive?: boolean) => void
}) {
  const [list, setList] = useState<RenderEntry[] | null>(null)
  const listRef = useRef<RenderEntry[] | null>(null)
  useEffect(() => { listRef.current = list }, [list])
  const [err, setErr] = useState<string | null>(null)
  // Delete: tick finished renders, then confirm; the server deletes them all or none.
  const [sel, dispatch] = useReducer(selection, NO_SELECTION)
  const load = useCallback(() => {
    api.renders(sequenceId).then((r) => { setList(r.renders); dispatch({ type: 'list', list: r.renders }); setErr(null) })
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)))
  }, [sequenceId])
  useEffect(() => { load() }, [load])
  const ids = useMemo(() => new Set((list ?? []).map((r) => r.job.id)), [list])
  useEffect(() => onJobUpdate((j) => {
    if (!ids.has(j.id)) return
    dispatch({ type: 'job', id: j.id, status: j.status })   // a render that runs again leaves the selection
    if (ENDED.includes(j.status)) {
      const r = listRef.current?.find((x) => x.job.id === j.id)
      if (r && !ENDED.includes(r.job.status)) {
        const what = `${renderName(r)} ${j.status === 'completed' ? 'done' : j.status === 'failed' ? 'failed' : j.status}`
        // Polite for every outcome, a failure included (plan §8 K8).
        announce?.(j.status === 'failed' && j.error_summary ? `${what}: ${j.error_summary}` : what)
      }
      load(); if (j.status === 'completed') onExported?.(); return
    }
    setList((l) => l && applyJob(l, { id: j.id, status: j.status, progress: j.progress ?? undefined,
      current_step: j.current_step ?? undefined }))
  }), [ids, load, onExported, announce])
  // Retry: one request per render at a time (the gate answers at once, before React re-renders), the
  // button disabled meanwhile; the server queues the same render again and refuses a second request.
  const gate = useRef(new RetryGate())
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set())
  const retry = async (id: string) => {
    if (!gate.current.begin(id)) return
    dispatch({ type: 'retry', id })                         // untick it for good, close a confirmation
    setPending((p) => new Set(p).add(id))
    try {
      const r = await api.retryJob(id)
      if (r.job) { setList((l) => l && applyJob(l, r.job!)); dispatch({ type: 'job', id, status: r.job.status }) }
      setErr(null)
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally {
      gate.current.end(id)
      setPending((p) => { const n = new Set(p); n.delete(id); return n })
      load()
    }
  }
  const remove = async (jobIds: string[]) => {
    try {
      await api.deleteRenders(sequenceId, jobIds)
      const gone = (listRef.current ?? []).filter((r) => jobIds.includes(r.job.id)).map(renderName)
      announce?.(`Deleted ${gone.length === 1 ? gone[0] : `${gone.length} renders: ${gone.join('; ')}`}`)
      dispatch({ type: 'deleted' }); setErr(null)
      setList((l) => l && l.filter((r) => !jobIds.includes(r.job.id)))
      onExported?.()
      return true
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
      return false
    } finally { load() }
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
          <RenderForm doc={doc} sequenceId={sequenceId} revision={revision} saved={saved} onStarted={(f) => { load(); announce?.(`${FORMAT_LABEL[f] ?? f} render of revision ${revision} started`) }} />
        </section>
        <section className="em-history" aria-label="Renders of this sequence">
          <h3 className="meta-title">Renders of this sequence</h3>
          <p className="small muted">Exports go into this project's media, named after the sequence and revision.</p>
          {list && <DeleteBar list={list} pending={pending} sel={sel} dispatch={dispatch} onDelete={remove} />}
          <RenderHistory fps={doc.settings.fps} list={list} err={err} pending={pending} checked={sel.checked}
            onCheck={(id) => dispatch({ type: 'toggle', id })} onCancel={(id) => void cancel(id)} onRetry={(id) => void retry(id)} />
        </section>
      </div>
    </ModalDialog>
  )
}
