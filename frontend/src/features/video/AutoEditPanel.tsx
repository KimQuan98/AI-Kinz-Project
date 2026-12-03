import { AlertTriangle, Check, Clapperboard, Eye, EyeOff, Info, Loader2, Scissors, Sparkles, Trash2, Undo2, Wand2 } from 'lucide-react'
import { useState } from 'react'
import { ModalDialog } from '../../components/Dialog'
import { Button } from '../../components/ui'
import type { MediaInfo } from './commands'
import type { PlanGoal, PlanOp, PlanRecord, Timeline } from '../../types/video'
import { planTotals } from './planOverlay'
import type { AutoEdit } from './useAutoEdit'

function clock(us: number): string {
  const s = us / 1e6
  const m = Math.floor(s / 60)
  return `${m}:${(s - m * 60).toFixed(1).padStart(4, '0')}`
}

const GOALS: { id: PlanGoal; title: string; text: string }[] = [
  { id: 'remove_silences', title: 'Remove silences', text: 'Cut pauses that are quiet on every dialogue and effects track.' },
  { id: 'dead_air', title: 'Trim dead air at the start and end', text: 'Black or frozen picture with silence at the very start or end.' },
  { id: 'scene_markers', title: 'Mark scene changes', text: 'Markers at the scene cuts measured in the picture.' },
  { id: 'short_form', title: 'Suggest short clips', text: '15–60 s parts ranked by speech, loudness and scene changes, as new sequences.' },
]

const DEFAULTS: Record<PlanGoal, Record<string, number | string | boolean>> = {
  remove_silences: { source: 'silence', threshold_db: -30, min_pause_s: 1.0, padding_s: 0.2, cut_music: false },
  dead_air: { cut_music: false },
  scene_markers: { split: false },
  short_form: { window_s: 30, count: 3, aspect: 'keep' },
}

function Num({ label, value, min, max, step, onChange, disabled, unit }: {
  label: string; value: number; min: number; max: number; step: number; unit: string
  onChange: (v: number) => void; disabled?: boolean
}) {
  return (
    <label className="ae-field">
      <span>{label}</span>
      <input type="number" value={value} min={min} max={max} step={step} disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))} aria-label={label} />
      <span className="small muted">{unit}</span>
    </label>
  )
}

function OpRow({ op, on, toggle, onSeek, onHover, names }: {
  op: PlanOp; on: boolean; toggle: () => void; onSeek: (us: number) => void
  onHover: (r: [number, number] | null) => void; names: (mid: string) => string
}) {
  const at = op.start_us ?? op.at_us ?? op.ranges?.[0]?.[0] ?? 0
  const label = op.op === 'remove_range' ? `${clock(op.start_us!)}–${clock(op.end_us!)}`
    : op.op === 'keep_only_ranges' ? `${clock(op.ranges![0]![0])}–${clock(op.ranges![op.ranges!.length - 1]![1])}` : clock(at)
  const ev = op.evidence[0]
  return (
    <li className={`ae-op${on ? '' : ' off'}`} data-op={op.id}
      onMouseEnter={() => onHover(op.op === 'remove_range' ? [op.start_us!, op.end_us!] : op.op === 'keep_only_ranges' ? op.ranges![0]! : null)}
      onMouseLeave={() => onHover(null)}>
      <label className="ae-op-head">
        <input type="checkbox" checked={on} onChange={toggle} aria-label={`Use ${label}`} />
        <span className="ae-op-kind">{op.op === 'remove_range' ? <Scissors size={12} /> : op.op === 'keep_only_ranges' ? <Clapperboard size={12} /> : <Sparkles size={12} />}</span>
        <button type="button" className="range-chip" onClick={() => onSeek(at)} title="Move the playhead here">{label}</button>
        {op.score != null && op.op === 'keep_only_ranges' && <span className="ae-score">score {op.score.toFixed(2)}</span>}
      </label>
      <p className="small">{op.reason}</p>
      {ev && (
        <p className="small muted ae-ev">
          Evidence: {names(ev.media_id)} {ev.source_range_s[0].toFixed(2)}–{ev.source_range_s[1].toFixed(2)} s · {ev.measure}
          {op.evidence.length > 1 ? ` (+${op.evidence.length - 1} more)` : ''}
        </p>
      )}
      {(op.notes ?? []).length > 0 && <p className="small muted">{op.notes!.join(' · ')}</p>}
    </li>
  )
}

function reportLines(p: PlanRecord): string[] {
  const r = p.report as Record<string, unknown>
  const out: string[] = []
  if (p.goal === 'remove_silences') {
    const short = r.kept_short as number
    if (short) out.push(`${short} shorter pause${short === 1 ? '' : 's'} kept (below the minimum).`)
    const blocked = (r.blocked_by ?? {}) as Record<string, number>
    for (const [name, n] of Object.entries(blocked)) out.push(`${n} pause${n === 1 ? '' : 's'} kept: “${name}” has sound there.`)
    if (r.source === 'silence') out.push(`Measured with silencedetect at ${r.threshold_db} dB.`)
    else out.push('Pauses between speech, from Silero VAD.')
  }
  for (const n of (r.notes as string[] | undefined) ?? []) out.push(n)
  if (p.goal === 'short_form') {
    if (r.engine) out.push(`Speech measure: ${r.engine}.`)
    for (const x of (r.excluded as string[] | undefined) ?? []) out.push(`Not used: ${x}.`)
  }
  return out
}

/**
 * The Auto Edit tab (PHASE3_M5_PLAN §5): choose a goal, plan it (a server job
 * over measured findings), review every operation with its reason and
 * evidence on the timeline, preview the result, then apply it explicitly as
 * a new revision — or create short clips as new sequences.
 */
export function AutoEditPanel({ ae, doc, revision, saved, media, speechInstalled, onSeek, onHover, onOpenSequence }: {
  ae: AutoEdit
  doc: Timeline
  revision: number
  saved: boolean
  media: Map<string, MediaInfo & { url?: string }>
  speechInstalled: boolean
  onSeek: (us: number) => void
  onHover: (r: [number, number] | null) => void
  onOpenSequence: (id: string) => void
}) {
  const [goal, setGoal] = useState<PlanGoal>('remove_silences')
  const [params, setParams] = useState(DEFAULTS)
  const [confirm, setConfirm] = useState(false)
  const pr = params[goal]
  const set = (k: string, v: number | string | boolean) => setParams((p) => ({ ...p, [goal]: { ...p[goal], [k]: v } }))
  const running = !!ae.job && !['completed', 'failed', 'cancelled', 'interrupted'].includes(ae.job.status)
  const plan = ae.current
  const outdated = !!plan && plan.status === 'proposed' && plan.base_revision !== revision
  const names = (mid: string) => media.get(mid)?.filename ?? 'file'
  const trackName = (id: string) => doc.tracks.find((t) => t.id === id)?.name ?? id
  const totals = plan ? planTotals(plan.plan, ae.enabled) : null
  const music = doc.tracks.filter((t) => t.kind === 'audio' && t.role === 'music')
  const shortForm = plan?.goal === 'short_form'

  return (
    <div className="auto-edit">
      <p className="small muted">
        Suggestions come from measurements (silence, picture and loudness) and stated rules, not from understanding
        what is said or shown. Nothing changes until you apply it, and every change can be undone.
      </p>
      <fieldset className="ae-goals">
        <legend className="meta-title">Goal</legend>
        {GOALS.map((g) => (
          <label key={g.id} className={`ae-goal${goal === g.id ? ' on' : ''}`}>
            <input type="radio" name="ae-goal" checked={goal === g.id} onChange={() => setGoal(g.id)} />
            <span><strong>{g.title}</strong><span className="small muted">{g.text}</span></span>
          </label>
        ))}
      </fieldset>
      <div className="ae-params">
        {goal === 'remove_silences' && (
          <>
            <label className="ae-field">
              <span>Find</span>
              <select value={String(pr.source)} onChange={(e) => set('source', e.target.value)} aria-label="Find">
                <option value="silence">Silence (level below a threshold)</option>
                <option value="pauses" disabled={!speechInstalled}>Pauses between speech (Silero VAD){speechInstalled ? '' : ' — not installed'}</option>
              </select>
            </label>
            <Num label="Silence threshold" value={Number(pr.threshold_db)} min={-60} max={-20} step={1} unit="dB"
              disabled={pr.source === 'pauses'} onChange={(v) => set('threshold_db', v)} />
            <Num label="Minimum pause" value={Number(pr.min_pause_s)} min={0.5} max={10} step={0.1} unit="s (before padding)"
              onChange={(v) => set('min_pause_s', v)} />
            <Num label="Keep each side" value={Number(pr.padding_s)} min={0} max={1} step={0.05} unit="s"
              onChange={(v) => set('padding_s', v)} />
          </>
        )}
        {goal === 'scene_markers' && (
          <label className="ae-check"><input type="checkbox" checked={!!pr.split} onChange={(e) => set('split', e.target.checked)} /> Also split the clips there</label>
        )}
        {goal === 'short_form' && (
          <>
            <Num label="Clip length" value={Number(pr.window_s)} min={15} max={60} step={1} unit="s" onChange={(v) => set('window_s', v)} />
            <Num label="Suggestions" value={Number(pr.count)} min={1} max={10} step={1} unit="" onChange={(v) => set('count', v)} />
            <label className="ae-field">
              <span>Shape</span>
              <select value={String(pr.aspect)} onChange={(e) => set('aspect', e.target.value)} aria-label="Shape">
                <option value="keep">Same as this sequence</option>
                <option value="9:16">Vertical 9:16 (static face-centred framing)</option>
              </select>
            </label>
          </>
        )}
        {(goal === 'remove_silences' || goal === 'dead_air') && music.length > 0 && (
          <label className="ae-check">
            <input type="checkbox" checked={!!pr.cut_music} onChange={(e) => set('cut_music', e.target.checked)} /> Also cut music
            <span className="small muted"> (off: music keeps playing under the shorter edit)</span>
          </label>
        )}
      </div>
      <div className="ae-actions">
        <Button variant="primary" disabled={!saved || running || ae.busy || !!ae.waiting}
          title={saved ? 'Plan from the saved version of this sequence' : 'Save the sequence first'}
          onClick={() => void ae.makePlan(goal, pr)}>
          <Wand2 size={14} /> Plan
        </Button>
        {!saved && <span className="small muted">Save first: plans are made from the saved version.</span>}
      </div>
      {ae.waiting && (
        <p className="prep-inline" role="status"><Loader2 size={13} className="spin" /> Analysing {ae.waiting.media.length} file{ae.waiting.media.length === 1 ? '' : 's'} first…</p>
      )}
      {running && (
        <p className="prep-inline" role="status"><Loader2 size={13} className="spin" /> {ae.job!.step ?? 'Waiting to start'} · {Math.round(ae.job!.progress)}%</p>
      )}
      {ae.error && <p className="form-error" role="alert"><AlertTriangle size={13} /> {ae.error.text}</p>}
      {ae.applied && (
        <div className="notice ae-applied" role="status">
          <Check size={14} /> Applied as revision {ae.applied.revision}.
          <Button size="sm" onClick={() => void ae.undo()} disabled={ae.busy}><Undo2 size={13} /> Undo</Button>
        </div>
      )}

      {plan && (
        <section className="ae-plan" aria-label="Plan">
          <div className="ae-plan-head">
            <h4 className="meta-title">{GOALS.find((g) => g.id === plan.goal)?.title}</h4>
            <span className={`ae-status ${plan.status}`}>{plan.status === 'proposed' ? 'Proposed' : plan.status === 'applied' ? 'Applied' : plan.status === 'stale' ? 'Out of date' : 'Discarded'}</span>
          </div>
          {plan.status === 'stale' && <p className="small form-error">The sequence changed while this plan was made. Plan again.</p>}
          {outdated && <p className="small form-error">The sequence changed since this plan was made (revision {plan.base_revision}). Plan again to apply it.</p>}
          {reportLines(plan).map((l, i) => <p key={i} className="small muted"><Info size={12} /> {l}</p>)}
          {plan.plan.ops.length === 0 && <p className="small">Nothing to change: no operation met the rules.</p>}
          {plan.plan.ops.length > 0 && !shortForm && (
            <p className="small">
              Cuts on: {plan.plan.ripple_tracks.map(trackName).join(', ') || 'no tracks (markers only)'}.
              {music.filter((t) => !plan.plan.ripple_tracks.includes(t.id)).map((t) => ` “${t.name}” is not affected.`).join('')}
            </p>
          )}
          {plan.plan.ops.length > 0 && (
            <>
              <div className="ae-toggles">
                <Button size="sm" onClick={() => ae.setAll(true)}>All</Button>
                <Button size="sm" onClick={() => ae.setAll(false)}>None</Button>
                {totals && !shortForm && (
                  <span className="small" role="status">{totals.enabled} of {totals.of} chosen{totals.removedUs ? ` · removes ${clock(totals.removedUs)}` : ''}</span>
                )}
              </div>
              <ul className="ae-ops">
                {plan.plan.ops.map((o) => (
                  <OpRow key={o.id} op={o} on={ae.enabled.has(o.id)} toggle={() => ae.toggle(o.id)} onSeek={onSeek}
                    onHover={onHover} names={names} />
                ))}
              </ul>
            </>
          )}
          {plan.status === 'proposed' && !shortForm && plan.plan.ops.length > 0 && (
            <div className="ae-actions">
              {ae.preview
                ? <Button onClick={ae.hidePreview}><EyeOff size={14} /> Back to plan</Button>
                : <Button onClick={() => void ae.showResult()} disabled={ae.enabled.size === 0 || ae.busy}><Eye size={14} /> Show result</Button>}
              <Button variant="primary" disabled={ae.enabled.size === 0 || ae.busy || outdated} onClick={() => setConfirm(true)}>
                <Check size={14} /> Apply…
              </Button>
              <Button onClick={() => void ae.discard()} disabled={ae.busy}><Trash2 size={14} /> Discard</Button>
            </div>
          )}
          {ae.preview && (
            <div className="ae-preview small" role="status">
              <p>Result (not applied): {clock(ae.preview.report.duration_before_us ?? 0)} → {clock(ae.preview.duration_us)}.</p>
              {ae.preview.report.audio_only_tail_us > 0 && (
                <p>Picture and dialogue end at {clock(ae.preview.report.rippled_end_after)}; the sequence stays
                  {' '}{clock(ae.preview.duration_us)} because the music runs on: {clock(ae.preview.report.audio_only_tail_us)} of
                  {' '}music after the picture ends.</p>
              )}
              {ae.preview.report.cues_deleted.length + ae.preview.report.cues_trimmed.length > 0 && (
                <p>Captions: {ae.preview.report.cues_trimmed.length} trimmed, {ae.preview.report.cues_deleted.length} removed.</p>
              )}
              {ae.preview.report.markers_moved.length > 0 && <p>{ae.preview.report.markers_moved.length} marker(s) inside a cut moved to the cut.</p>}
              {ae.preview.report.transitions_dropped.map((d) => <p key={d.item}>Transition on a clip dropped: {d.reason}.</p>)}
              {ae.preview.report.splits_dropped.map((d) => <p key={d.op}>Split at {clock(d.at_us)} dropped: {d.reason}.</p>)}
            </div>
          )}
          {plan.status === 'proposed' && shortForm && plan.plan.ops.length > 0 && (
            <div className="ae-actions">
              <Button variant="primary" disabled={ae.enabled.size === 0 || ae.busy}
                onClick={() => void ae.createSequences([...ae.enabled])}>
                <Clapperboard size={14} /> Create {ae.enabled.size} new sequence{ae.enabled.size === 1 ? '' : 's'}
              </Button>
              <span className="small muted">This sequence is not changed.</span>
            </div>
          )}
          {ae.created.length > 0 && (
            <ul className="ae-created" aria-label="New sequences">
              {ae.created.map((c) => (
                <li key={c.id}><Check size={13} /> <button type="button" className="link-btn" onClick={() => onOpenSequence(c.id)}>{c.name}</button></li>
              ))}
            </ul>
          )}
        </section>
      )}

      {confirm && plan && totals && (
        <ModalDialog role="alertdialog" label="Apply Auto Edit" onEscape={() => setConfirm(false)}>
            <h2>Apply {totals.enabled} change{totals.enabled === 1 ? '' : 's'}?</h2>
            <p className="muted">
              {totals.removedUs ? `Removes ${clock(totals.removedUs)} on ${plan.plan.ripple_tracks.map(trackName).join(', ')}. ` : ''}
              {music.filter((t) => !plan.plan.ripple_tracks.includes(t.id)).map((t) => `“${t.name}” is not affected. `).join('')}
              This saves a new revision of the sequence; Undo or the History restores revision {revision}. The media
              files are not changed and nothing is rendered.
            </p>
            <div className="dialog-actions">
              <Button onClick={() => setConfirm(false)}>Cancel</Button>
              <Button variant="primary" onClick={() => { setConfirm(false); void ae.apply() }}>Apply</Button>
            </div>
        </ModalDialog>
      )}
    </div>
  )
}
