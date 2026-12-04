import { AudioLines, Repeat, Scissors, Volume2, VolumeX } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button } from '../../components/ui'
import type { AnalysisState, AudioItem, AudioTrack, Timeline } from '../../types/video'
import {
  AUDIO_ROLES, type Denoise, type EditResult, type MediaInfo, denoiseOf, findItem, loopToFill, removeLoop, setClipProps,
  setItemDenoise, setMaster, setTrackDuck, setTrackRole,
} from './commands'
import type { DuckResult } from './duck'
import { levelDb, masterLevel, trackLevel } from './audioEngine'
import * as loops from './loops'
import { isActiveJob } from './analysisControls'

const ROLE_LABEL: Record<AudioTrack['role'], string> = { dialogue: 'Dialogue', music: 'Music', effects: 'Effects', other: 'Other' }
const M7 = 'Saved now; heard in the rendered preview and export (M7).'
const METER_MS = 250                       // ≤ 4 updates a second (screen readers are not flooded)
const METER_FLOOR = -60

const fmtDb = (db: number) => `${db > 0 ? '+' : ''}${db.toFixed(1)} dB`

/** A level meter (role="meter"): the bar and the value a screen reader reads. */
function Meter({ label, db }: { label: string; db: number }) {
  const v = Math.max(METER_FLOOR, Math.min(0, db))
  const pct = ((v - METER_FLOOR) / -METER_FLOOR) * 100
  return (
    <div className="mx-meter" role="meter" aria-label={label} aria-valuemin={METER_FLOOR} aria-valuemax={0}
      aria-valuenow={Math.round(v)} aria-valuetext={v <= METER_FLOOR ? 'silent' : `${Math.round(v)} dB`}>
      <span className={`mx-meter-bar${v > -3 ? ' hot' : ''}`} style={{ width: `${pct}%` }} />
    </div>
  )
}

/** A dB slider that commits once, when released (one undo step per change). */
function Fader({ label, value, min, max, onCommit, live }: {
  label: string; value: number; min: number; max: number; onCommit: (v: number) => void; live?: (v: number) => void
}) {
  const [draft, setDraft] = useState<number | null>(null)
  const v = draft ?? value
  const commit = () => { if (draft != null && draft !== value) onCommit(draft); setDraft(null) }
  return (
    <label className="ci-field mx-fader">
      <span>{label} <span className="muted">{fmtDb(v)}</span></span>
      <input type="range" min={min} max={max} step={0.5} value={v} aria-valuetext={`${v.toFixed(1)} decibels`}
        onChange={(e) => { const x = Number(e.target.value); setDraft(x); live?.(x) }}
        onPointerUp={commit} onKeyUp={commit} onBlur={commit} />
    </label>
  )
}

/** Live levels while the preview plays (read from the Web Audio meters). */
function useLevels(trackIds: string[], playing: boolean) {
  const [lv, setLv] = useState<{ master: number; tracks: Record<string, number> }>({ master: -100, tracks: {} })
  const key = trackIds.join(',')
  useEffect(() => {
    const read = () => setLv({ master: levelDb(masterLevel()), tracks: Object.fromEntries(key.split(',').filter(Boolean).map((id) => [id, levelDb(trackLevel(id))])) })
    read()
    if (!playing) return
    const h = window.setInterval(read, METER_MS)
    return () => window.clearInterval(h)
  }, [key, playing])
  return lv
}

export interface ExtractState { mediaId: string; status: string; progress: number; error: string | null; name?: string }

/**
 * The Audio tab (M6 S3, PHASE3_M6_PLAN §7.1): one strip per audio track
 * (volume, mute, solo, role, meter), analysis-based ducking, the master
 * (volume and meter heard in Quick preview; loudness target and limiter saved
 * for the render, M7), the selected clip (volume, mute, noise reduction, loop)
 * and Extract audio. Every change is one undoable command.
 */
export function AudioMixer({ doc, media, selection, envelope, analyses, playing, readOnly, onCommit, onTrackProps,
  onAnalyse, extract, extractMid, onExtract, onSelectTrack }: {
  doc: Timeline
  media: Map<string, MediaInfo & { url?: string; removed?: boolean }>
  selection: string[]
  envelope: DuckResult | null
  analyses: Record<string, AnalysisState | undefined>
  playing: boolean
  readOnly?: boolean
  onCommit: (r: EditResult) => void
  onTrackProps: (trackId: string, patch: Partial<{ muted: boolean; solo: boolean; gain_db: number }>) => void
  onAnalyse: (mediaIds: string[]) => void
  extract: ExtractState | null
  /** The file whose sound can be extracted (the selected clip's file, else the bin's), or null. */
  extractMid: string | null
  onExtract: (mediaId: string) => void
  onSelectTrack?: (id: string) => void
}) {
  const tracks = doc.tracks.filter((t): t is AudioTrack => t.kind === 'audio')
  const lv = useLevels(tracks.map((t) => t.id), playing)
  const name = (mid: string) => media.get(mid)?.filename ?? 'a file'
  const anySolo = tracks.some((t) => t.solo)
  const ducked = tracks.filter((t) => t.duck)
  const rate = doc.settings.sample_rate

  const clipHit = selection.length === 1 ? findItem(doc, selection[0]!) : null
  const clip = clipHit && clipHit.track.kind === 'audio' ? { item: clipHit.item as AudioItem, track: clipHit.track as AudioTrack } : null

  return (
    <div className="mixer" aria-label="Audio mixer" role="region">
      <section className="meta-block" aria-labelledby="mx-tracks">
        <h4 className="meta-title" id="mx-tracks">Tracks</h4>
        {tracks.map((t) => {
          const silenced = t.muted || (anySolo && !t.solo)
          return (
            <div key={t.id} className={`mx-strip${silenced ? ' silenced' : ''}`} role="group" aria-label={`Track ${t.name}`} data-track={t.id}>
              <div className="mx-strip-head">
                <button type="button" className="mx-name" onClick={() => onSelectTrack?.(t.id)} title="Show in the Inspector">{t.name}</button>
                <select className="select sm" aria-label={`Role of ${t.name}`} value={t.role} disabled={readOnly}
                  onChange={(e) => onCommit(setTrackRole(doc, t.id, e.target.value as AudioTrack['role']))}>
                  {AUDIO_ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                </select>
                <Button size="sm" aria-pressed={t.muted} aria-label={`Mute ${t.name}`} disabled={readOnly}
                  className={t.muted ? 'on' : ''} onClick={() => onTrackProps(t.id, { muted: !t.muted })}>M</Button>
                <Button size="sm" aria-pressed={t.solo} aria-label={`Solo ${t.name}`} disabled={readOnly}
                  className={t.solo ? 'on' : ''} onClick={() => onTrackProps(t.id, { solo: !t.solo })}>S</Button>
              </div>
              <Fader label="Volume" value={t.gain_db} min={-60} max={12} onCommit={(v) => onTrackProps(t.id, { gain_db: v })} />
              <Meter label={`${t.name} level`} db={lv.tracks[t.id] ?? -100} />
            </div>
          )
        })}
      </section>

      <section className="meta-block" aria-labelledby="mx-duck">
        <h4 className="meta-title" id="mx-duck">Lower under dialogue (analysis-based)</h4>
        <p className="small muted">
          A track set here is lowered where the analysis found speech (or sound) in the dialogue that can be heard
          over it. It follows the saved analysis, not a live compressor, and plays in Quick preview.
        </p>
        {tracks.map((t) => (
          <DuckRow key={t.id} doc={doc} track={t} readOnly={readOnly} onCommit={onCommit} />
        ))}
        {ducked.length > 0 && envelope && (envelope.status === 'needs_analysis' ? (
          <div className="notice mx-duck-status" role="alert" data-testid="duck-status" data-status="needs_analysis">
            <span>
              Ducking needs the analysis of {envelope.missing.map(name).join(', ')}. Nothing is lowered until
              {envelope.missing.length === 1 ? ' it is' : ' they are'} analysed.
            </span>
            {envelope.missing.some((m) => isActiveJob(analyses[m]?.job ?? null)) ? (
              <span className="small">Analysing… {Math.max(...envelope.missing.map((m) => analyses[m]?.job?.progress ?? 0))}%</span>
            ) : (
              <Button size="sm" disabled={readOnly} onClick={() => onAnalyse(envelope.missing)}>
                <AudioLines size={13} /> Analyse {envelope.missing.length === 1 ? 'it' : `${envelope.missing.length} files`}
              </Button>
            )}
          </div>
        ) : (
          <div className="notice info mx-duck-status" role="status" data-testid="duck-status" data-status="ready">
            {ducked.map((t) => {
              const e = envelope.tracks[t.id]
              const n = e?.ranges.length ?? 0
              return <span key={t.id}>{t.name}: {n ? `lowered by ${t.duck!.amount_db} dB in ${n} place${n === 1 ? '' : 's'}` : 'no dialogue is heard under it'}{envelope.kind ? ` (${envelope.kind === 'speech' ? 'speech detection' : 'sound detection'})` : ''}. </span>
            })}
            {envelope.not_heard.length > 0 && <span className="small muted">Not analysed but not heard under it: {envelope.not_heard.map(name).join(', ')}.</span>}
          </div>
        ))}
      </section>

      <section className="meta-block" aria-labelledby="mx-master">
        <h4 className="meta-title" id="mx-master">Master</h4>
        <Fader label="Master volume" value={doc.master.gain_db} min={-30} max={12} onCommit={(v) => onCommit(setMaster(doc, { gain_db: v }))} />
        <Meter label="Master level" db={lv.master} />
        <label className="ci-field">
          <span>Loudness target</span>
          <select className="select sm" value={doc.master.loudness_target} disabled={readOnly} aria-describedby="mx-m7"
            onChange={(e) => onCommit(setMaster(doc, { loudness_target: e.target.value as Timeline['master']['loudness_target'] }))}>
            <option value="off">Off</option>
            <option value="-14">−14 LUFS (streaming)</option>
            <option value="-16">−16 LUFS (podcasts, mobile)</option>
            <option value="-23">−23 LUFS (broadcast)</option>
          </select>
        </label>
        <label className="check-row">
          <input type="checkbox" checked={doc.master.limiter} disabled={readOnly} aria-describedby="mx-m7"
            onChange={(e) => onCommit(setMaster(doc, { limiter: e.target.checked }))} /> Limiter (peaks at most −1 dBTP)
        </label>
        <p className="small muted m7-label" id="mx-m7" data-testid="m7-label">Loudness and limiter: {M7}</p>
      </section>

      <section className="meta-block" aria-labelledby="mx-clip">
        <h4 className="meta-title" id="mx-clip">Selected clip</h4>
        {!clip ? <p className="small muted">Select one sound clip on the timeline for its volume, noise reduction and loop.</p> : (
          <ClipAudio doc={doc} media={media} item={clip.item} track={clip.track} rate={rate} readOnly={readOnly} onCommit={onCommit} />
        )}
        {extractMid && media.get(extractMid)?.has_audio && (
          <div className="mx-extract">
            <Button size="sm" disabled={readOnly || (extract?.mediaId === extractMid && ['queued', 'validating', 'scheduled', 'processing'].includes(extract.status))}
              onClick={() => onExtract(extractMid)}><Scissors size={13} /> Extract audio</Button>
            <span className="small muted">Saves the sound of “{name(extractMid)}” as a new audio file in this project (the original is not changed).</span>
          </div>
        )}
        {extract && (
          <p className={`small${extract.error ? ' form-error' : ''}`} role={extract.error ? 'alert' : 'status'} data-testid="extract-status">
            {extract.error ? `Extracting the sound failed: ${extract.error}`
              : extract.status === 'completed' ? `Added “${extract.name ?? 'the audio file'}” to the project.`
                : `Extracting the sound… ${extract.progress}%`}
          </p>
        )}
      </section>
    </div>
  )
}

function DuckRow({ doc, track, readOnly, onCommit }: { doc: Timeline; track: AudioTrack; readOnly?: boolean; onCommit: (r: EditResult) => void }) {
  const d = track.duck
  const under = AUDIO_ROLES.filter((r) => r !== track.role)
  const set = (patch: Partial<NonNullable<AudioTrack['duck']>>) => onCommit(setTrackDuck(doc, track.id, { ...d!, ...patch }))
  return (
    <div className="mx-duck" role="group" aria-label={`Ducking of ${track.name}`}>
      <label className="check-row">
        <input type="checkbox" checked={!!d} disabled={readOnly}
          onChange={(e) => onCommit(setTrackDuck(doc, track.id, e.target.checked
            ? { under: under.includes('dialogue') ? 'dialogue' : under[0]!, amount_db: 12, attack_ms: 20, release_ms: 400 } : null))} />
        Lower “{track.name}”
      </label>
      {d && (
        <div className="mx-duck-fields">
          <label className="ci-field"><span>under</span>
            <select className="select sm" value={d.under} disabled={readOnly} onChange={(e) => set({ under: e.target.value as AudioTrack['role'] })}>
              {under.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
            </select>
          </label>
          <NumberField label="by (dB)" value={d.amount_db} min={0} max={40} step={0.5} disabled={readOnly} onCommit={(v) => set({ amount_db: v })} />
          <NumberField label="attack (ms)" value={d.attack_ms} min={1} max={2000} step={1} disabled={readOnly} onCommit={(v) => set({ attack_ms: v })} />
          <NumberField label="release (ms)" value={d.release_ms} min={10} max={5000} step={10} disabled={readOnly} onCommit={(v) => set({ release_ms: v })} />
        </div>
      )}
    </div>
  )
}

function NumberField({ label, value, min, max, step, disabled, onCommit }: {
  label: string; value: number; min: number; max: number; step: number; disabled?: boolean; onCommit: (v: number) => void
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const commit = () => {
    if (draft == null) return
    const v = Number(draft)
    setDraft(null)
    if (Number.isFinite(v) && v !== value) onCommit(Math.min(max, Math.max(min, v)))
  }
  return (
    <label className="ci-field mx-num"><span>{label}</span>
      <input className="input sm" type="number" min={min} max={max} step={step} value={draft ?? String(value)} disabled={disabled}
        onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === 'Enter') commit(); if (e.key === 'Escape') setDraft(null) }} />
    </label>
  )
}

function ClipAudio({ doc, media, item, track, rate, readOnly, onCommit }: {
  doc: Timeline; media: Map<string, MediaInfo>; item: AudioItem; track: AudioTrack; rate: number; readOnly?: boolean
  onCommit: (r: EditResult) => void
}) {
  const dn = denoiseOf(item)
  const [strength, setStrength] = useState<number | null>(null)
  const setDn = (v: Denoise) => onCommit(setItemDenoise(doc, item.id, v, media))
  const lp = item.loop ? loops.params(item, rate) : null
  return (
    <div className="mx-clip" role="group" aria-label={`Sound of ${media.get(item.media_id)?.filename ?? 'clip'}`}>
      <p className="small">{media.get(item.media_id)?.filename ?? 'Missing file'} · on “{track.name}”</p>
      <Fader label="Clip volume" value={item.gain_db} min={-60} max={24}
        onCommit={(v) => onCommit(setClipProps(doc, item.id, { gain_db: v }, media))} />
      <label className="check-row">
        <input type="checkbox" checked={item.muted} disabled={readOnly}
          onChange={(e) => onCommit(setClipProps(doc, item.id, { muted: e.target.checked }, media))} />
        {item.muted ? <VolumeX size={13} /> : <Volume2 size={13} />} Mute this clip
      </label>
      <label className="ci-field">
        <span>Noise reduction</span>
        <select className="select sm" value={dn?.method ?? 'off'} disabled={readOnly} aria-describedby="mx-dn-m7"
          onChange={(e) => setDn(e.target.value === 'off' ? null : { method: e.target.value as 'afftdn' | 'anlmdn', strength: dn?.strength ?? 10 })}>
          <option value="off">Off</option>
          <option value="afftdn">Steady noise (hum, hiss)</option>
          <option value="anlmdn">Changing noise (slower)</option>
        </select>
      </label>
      {dn && (
        <label className="ci-field">
          <span>Strength <span className="muted">{strength ?? dn.strength}</span></span>
          <input type="range" min={1} max={30} step={1} value={strength ?? dn.strength} disabled={readOnly} aria-describedby="mx-dn-m7"
            onChange={(e) => setStrength(Number(e.target.value))}
            onPointerUp={() => { if (strength != null) setDn({ ...dn, strength }); setStrength(null) }}
            onKeyUp={() => { if (strength != null) setDn({ ...dn, strength }); setStrength(null) }} />
        </label>
      )}
      <p className="small muted m7-label" id="mx-dn-m7">Noise reduction: {M7}</p>
      <div className="mx-loop" role="group" aria-label="Loop">
        {lp ? (
          <p className="small" data-testid="loop-info">
            <Repeat size={13} /> Loops a {(lp.B / rate).toFixed(2)} s section: plays {loops.playsTimes(item, rate).toFixed(1)} times.
          </p>
        ) : <p className="small muted">Plays once.</p>}
        <div className="ci-actions">
          <Button size="sm" disabled={readOnly} onClick={() => onCommit(loopToFill(doc, item.id, media))}><Repeat size={13} /> Loop to fill</Button>
          {lp && (
            <Button size="sm" disabled={readOnly || !loops.canRemoveLoop(item, rate)}
              title={!loops.canRemoveLoop(item, rate) ? 'It plays more than once: shorten it to one pass first' : undefined}
              onClick={() => onCommit(removeLoop(doc, item.id, media))}>Remove loop</Button>
          )}
        </div>
      </div>
    </div>
  )
}
