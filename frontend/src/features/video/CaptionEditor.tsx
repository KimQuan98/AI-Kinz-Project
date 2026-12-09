// The Captions tab (PHASE3_M6_PLAN.md §3.3–§3.5): caption tracks, SRT/VTT
// import with its report, export of a saved revision, the style panel and a
// virtualised cue list (up to 10,000 cues), and transcription with captions
// generated from it (M6 S4, TranscribePanel). Captions never need the
// optional speech-to-text engine.
import { AlertTriangle, Download, FileUp, LocateFixed, Merge, Plus, Scissors, Trash2 } from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { ModalDialog } from '../../components/Dialog'
import { FieldRow } from '../../components/InfoTip'
import { Button } from '../../components/ui'
import { ApiError, api } from '../../services/api'
import type { Media } from '../../types/api'
import type { CaptionCue, CaptionTrack, Fps, ParsedCaptions, Timeline } from '../../types/video'
import {
  addCaptionTrack, addCue, addCuesAtOffset, captionTracks, deleteCues, mergeWithNext, replaceCues, setCaptionLanguage,
  setCuePosition, setCueText, setCueTimes, splitCue, styleOf,
} from './captionCommands'
import type { CaptionFontState } from './captionFonts'
import { allState, liveChecks, toggleCheck } from './cueChecks'
import { canonicalLanguage, LANG_MAX, LANGUAGES, languageChoice, OTHER, validLanguage } from './captionLanguages'
import { captionWarnings, cps, isRegionalLang, lineCounts, REGIONAL_WARNING } from './captionRules'
import { CaptionPositionPanel } from './CaptionPosition'
import { CaptionStylePanel } from './CaptionStyle'
import { TranscribePanel } from './TranscribePanel'
import type { EditResult } from './commands'
import { frameOf, parseTime, timecode, timeOf } from './time'

const CAPTION_TRACK_HELP = 'The track you are viewing and editing. Generated and imported captions go into it, and each track has its own transcription.'
const TRACK_LANGUAGE_HELP = 'Identifies the language used in this subtitle track. Helps AI Kinz check font and regional character support. It does not translate the text.'
const LANGUAGE_CODE_HELP = 'Enter a standard language code for another language.'
// Row pitch of the virtualised caption list: every row has room for its time fields, text, line counts,
// warning line and buttons (8 px of it is the gap between rows).
const ROW_H = 204
const LIST_H = 430

/** A cue time field: the timecode; ↑/↓ one frame, Shift+↑/↓ one second;
 *  typed h:mm:ss:ff or seconds commit on Enter or blur; Escape restores. */
function CueTimeField({ label, valueUs, fps, disabled, onCommit }: {
  label: string; valueUs: number; fps: Fps; disabled: boolean; onCommit: (us: number) => void
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const [bad, setBad] = useState(false)
  const commit = () => {
    if (draft == null) return
    const v = parseTime(draft, fps)
    if (v == null) { setBad(true); return }
    setDraft(null); setBad(false)
    if (v !== valueUs) onCommit(v)
  }
  return (
    <label className="cue-time">
      <span className="small muted">{label}</span>
      <input className="input sm" inputMode="decimal" spellCheck={false} disabled={disabled} aria-invalid={bad || undefined}
        aria-label={`${label} time`} value={draft ?? timecode(valueUs, fps)}
        title="↑/↓ one frame, Shift+↑/↓ one second; or type h:mm:ss:ff or seconds"
        onChange={(e) => { setDraft(e.target.value); setBad(false) }} onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') { e.preventDefault(); commit() }
          else if (e.key === 'Escape') { e.preventDefault(); setDraft(null); setBad(false) }
          else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
            e.preventDefault()
            const dir = e.key === 'ArrowUp' ? 1 : -1
            const f = frameOf(valueUs, fps)
            const step = e.shiftKey ? Math.max(1, Math.round(fps.num / fps.den)) : 1
            setDraft(null)
            onCommit(timeOf(Math.max(0, f + dir * step), fps))
          }
        }} />
    </label>
  )
}

function CueRow({ doc, cue, index, track, fps, selected, checked, coverage, playheadUs, onCommit, onSelect, onCheck }: {
  doc: Timeline; cue: CaptionCue; index: number; track: CaptionTrack; fps: Fps; selected: boolean; checked: boolean
  coverage: CaptionFontState['coverage']; playheadUs: number
  onCommit: (r: EditResult, opts?: { group?: string }) => boolean; onSelect: (id: string, seek: boolean) => void
  onCheck: (shift: boolean) => void
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const caret = useRef<number | null>(null)
  const id = useId()
  const style = styleOf(track)
  const text = draft ?? cue.text
  const warnings = captionWarnings(text, cue.start_us, cue.end_us, style, track.language, coverage)
  const counts = lineCounts(text)
  const cpsNow = cps(text, cue.start_us, cue.end_us)
  const metaTitle = [...counts.map((n, i) => `Line ${i + 1}: ${n} of at most ${style.max_chars_per_line} characters`), `${cpsNow} characters per second`].join('\n')
  const lockedNote = track.locked ? ' (track locked)' : ''
  const commitText = () => {
    if (draft == null) return
    const r = setCueText(doc, cue.id, draft)
    if (onCommit(r)) setDraft(null)
  }
  return (
    <div className={`cue-row${selected ? ' selected' : ''}${checked ? ' checked' : ''}`} role="group" aria-label={`Caption ${index + 1}${lockedNote}`}
      data-cue-row={cue.id} style={{ height: ROW_H - 8 }}
      // Ticking is not selecting: selecting scrolls a partly visible row into view, which would move the
      // box away between mouse-down and mouse-up.
      onFocus={(e) => { if (!e.target.classList.contains('cue-check')) onSelect(cue.id, false) }}>
      <div className="cue-row-head">
        <div className="cue-pick">
          <input type="checkbox" className="cue-check" checked={checked} disabled={track.locked}
            aria-label={`Tick caption ${index + 1}`} title="Tick to delete several captions at once (Shift+click ticks a range)"
            data-testid="cue-check"
            onChange={(e) => onCheck((e.nativeEvent as MouseEvent).shiftKey === true)} />
          <button type="button" className="cue-num" aria-pressed={selected} title="Select this caption and move the playhead to it"
            onClick={() => onSelect(cue.id, true)}>{index + 1}</button>
        </div>
        <CueTimeField label="Start" valueUs={cue.start_us} fps={fps} disabled={track.locked}
          onCommit={(us) => onCommit(setCueTimes(doc, cue.id, us, cue.end_us))} />
        <CueTimeField label="End" valueUs={cue.end_us} fps={fps} disabled={track.locked}
          onCommit={(us) => onCommit(setCueTimes(doc, cue.id, cue.start_us, us))} />
      </div>
      <textarea className="input cue-text" rows={2} value={text} disabled={track.locked} aria-label={`Caption ${index + 1} text`}
        aria-describedby={`${id}-meta ${id}-warn`} spellCheck
        onChange={(e) => setDraft(e.target.value)}
        onSelect={(e) => { caret.current = e.currentTarget.selectionStart }}
        onBlur={commitText}
        onKeyDown={(e) => {
          if (e.key === 'Escape') { e.preventDefault(); setDraft(null) }
          if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); commitText() }
        }} />
      <div className="cue-meta small muted" id={`${id}-meta`} title={metaTitle}>
        {counts.map((n, i) => (
          <span key={i} className={n > style.max_chars_per_line ? 'warn' : undefined}>Line {i + 1}: {n}/{style.max_chars_per_line}</span>
        ))}
        <span className={cpsNow > 17 ? 'warn' : undefined}>{cpsNow} characters/s</span>
      </div>
      <div className="cue-warn small" id={`${id}-warn`} title={warnings.map((w) => w.message).join('\n')}>
        {warnings.length > 0 && <><AlertTriangle size={12} aria-hidden="true" /> {warnings[0]!.message}{warnings.length > 1 ? ` (+${warnings.length - 1} more)` : ''}</>}
      </div>
      <div className="cue-actions">
        <Button size="sm" disabled={track.locked} title="Split at the playhead (or the middle); the text splits at the cursor or the nearest word"
          onClick={() => onCommit(splitCue(doc, cue.id, playheadUs, draft == null ? caret.current : null))}>
          <Scissors size={12} /> Split</Button>
        <Button size="sm" disabled={track.locked || index === track.cues.length - 1} aria-label="Merge with next"
          title="Merge with the next caption" onClick={() => onCommit(mergeWithNext(doc, cue.id))}>
          <Merge size={12} /> Merge<span className="cue-merge-more"> with next</span></Button>
        <Button size="sm" variant="danger" disabled={track.locked} onClick={() => onCommit(deleteCues(doc, [cue.id]))}>
          <Trash2 size={12} /> Delete</Button>
        {cue.pos && (
          <Button size="sm" icon disabled={track.locked} data-testid="cue-default-position" aria-label="Default position"
            title={`Default position: this caption was moved in the frame (${Math.round(cue.pos.x * 100)}% across, ${Math.round(cue.pos.y * 100)}% down). Put it back with the other captions (Caption position, or Position in Style).`}
            onClick={() => onCommit(setCuePosition(doc, cue.id, null))}>
            <LocateFixed size={13} /></Button>)}
      </div>
    </div>
  )
}

function ImportDialog({ parsed, track, fps, onApply, onClose }: {
  parsed: ParsedCaptions; track: CaptionTrack; fps: Fps
  onApply: (mode: 'replace' | 'offset', offsetUs: number) => string | null; onClose: () => void
}) {
  const [mode, setMode] = useState<'replace' | 'offset'>(track.cues.length ? 'offset' : 'replace')
  const [offset, setOffset] = useState('0')
  const [error, setError] = useState<string | null>(null)
  const apply = () => {
    const off = parseTime(offset, fps)
    if (mode === 'offset' && off == null) { setError('Use h:mm:ss:ff, or seconds such as 12.5.'); return }
    setError(onApply(mode, off ?? 0))
  }
  return (
    <ModalDialog label="Import captions" onEscape={onClose} className="cap-import" initial="input[name=cap-mode]:checked">
      <h2>Import “{parsed.name ?? 'captions'}”</h2>
      <p className="muted">{parsed.format.toUpperCase()} file · {parsed.cues.length} caption{parsed.cues.length === 1 ? '' : 's'} read.
        Nothing is changed until you apply it; it is then one edit you can undo, saved as a checkpoint.</p>
      <h3 className="kbd-help-sub">Import report</h3>
      {parsed.report.length ? (
        <ul className="kbd-help-list small" data-testid="import-report">
          {parsed.report.map((r) => <li key={r.code}>{r.message}{r.line ? ` (first at line ${r.line})` : ''}</li>)}
        </ul>
      ) : <p className="small muted" data-testid="import-report">The file was read without changes.</p>}
      <fieldset className="cap-mode">
        <legend className="small">Into “{track.name}”</legend>
        <label className="check-row"><input type="radio" name="cap-mode" checked={mode === 'replace'} onChange={() => setMode('replace')} />
          Replace the track’s captions{track.cues.length ? ` (${track.cues.length} now)` : ''}</label>
        <label className="check-row"><input type="radio" name="cap-mode" checked={mode === 'offset'} onChange={() => setMode('offset')} />
          Add at an offset (overlaps with existing captions are listed and refused)</label>
        {mode === 'offset' && (
          <label className="ci-field"><span>Offset</span>
            <input className="input sm" value={offset} onChange={(e) => setOffset(e.target.value)} aria-label="Offset" /></label>
        )}
      </fieldset>
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="dialog-actions">
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" onClick={apply} disabled={track.locked}>{mode === 'replace' ? 'Replace track' : 'Add captions'}</Button>
      </div>
    </ModalDialog>
  )
}

/** The caption track's language: a menu of common languages, and "Other…" with a
 *  field for any standard (BCP 47) language code. A stored code that is not in
 *  the menu shows as Other with the code filled in; nothing is replaced unless
 *  the user picks or types another language. */
function LanguageField({ doc, track, onCommit }: {
  doc: Timeline; track: CaptionTrack; onCommit: (r: EditResult, opts?: { say?: string }) => boolean
}) {
  const stored = languageChoice(track.language)
  const [otherOpen, setOtherOpen] = useState(false)
  const [draft, setDraft] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const choice = otherOpen ? OTHER : stored
  const custom = draft ?? (stored === OTHER ? track.language : '')
  const ids = useId()
  const commitCustom = () => {
    if (draft == null) return
    const code = canonicalLanguage(draft)
    if (!code) { setErr(null); setDraft(null); return }                 // empty: keep the stored language
    if (!validLanguage(code)) { setErr(`“${draft.trim()}” is not a standard language code. Use a code such as fil, sw or pt-PT.`); return }
    setErr(null); setDraft(null)
    if (code !== track.language && onCommit(setCaptionLanguage(doc, track.id, code), { say: `Language set to ${code}` })) setOtherOpen(languageChoice(code) === OTHER)
  }
  return (
    <div className="cap-lang-block field-form">
      <FieldRow label="Track language" htmlFor={`${ids}-lang`} help={TRACK_LANGUAGE_HELP} helpId={`${ids}-help`} helpTestId="help-track-language"
        testId="row-track-language">
        <select id={`${ids}-lang`} className="select sm" value={choice} disabled={track.locked} aria-describedby={`${ids}-help`} data-testid="caption-language"
          onChange={(e) => {
            const v = e.target.value
            setErr(null); setDraft(null)
            if (v === OTHER) { setOtherOpen(true); return }
            setOtherOpen(false)
            if (v !== track.language) onCommit(setCaptionLanguage(doc, track.id, v), { say: `Language set to ${LANGUAGES.find((l) => l.code === v)?.label ?? v}` })
          }}>
          {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          <option value={OTHER}>Other…</option>
        </select>
      </FieldRow>
      {choice === OTHER && (
        <FieldRow label="Enter language code" htmlFor={`${ids}-code`} help={LANGUAGE_CODE_HELP} helpId={`${ids}-custom`}
          helpTestId="help-language-code" testId="row-language-code">
          <input id={`${ids}-code`} className="input sm" value={custom} disabled={track.locked} placeholder="e.g. fil, sw, pt-PT" maxLength={LANG_MAX}
            spellCheck={false} autoComplete="off" aria-invalid={err ? true : undefined} data-testid="caption-language-code"
            aria-describedby={`${ids}-custom ${ids}-err`}
            onChange={(e) => { setDraft(e.target.value); setErr(null) }} onBlur={commitCustom}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); commitCustom() } if (e.key === 'Escape') { setDraft(null); setErr(null) } }} />
          {err && <p id={`${ids}-err`} className="form-error" role="alert" data-testid="caption-language-error">{err}</p>}
        </FieldRow>
      )}
    </div>
  )
}

/** A request to open one caption in the list (double-click on the timeline, or E): `n` changes on every request. */
export interface OpenCueRequest { id: string; n: number }

export function CaptionEditor({ doc, sequenceId, revision, saved, projectId, projectMedia, selection, playheadUs, fonts,
  trackId, onTrackId, openCue, onOpenCue, onSelect, onSeek, onCommit, onCheckpoint, onMediaAdded }: {
  doc: Timeline; sequenceId: string; revision: number; saved: boolean; projectId: string; projectMedia: Media[]
  selection: string[]; playheadUs: number; fonts: CaptionFontState
  /** The selected caption track, kept by the page so it survives switching tabs; it is where generated captions go. */
  trackId: string | null; onTrackId: (id: string) => void
  openCue?: OpenCueRequest | null; onOpenCue?: (id: string) => void
  onSelect: (ids: string[]) => void; onSeek: (us: number) => void
  onCommit: (r: EditResult, opts?: { group?: string; say?: string }) => boolean
  onCheckpoint: (label: string) => Promise<void>; onMediaAdded?: () => void
}) {
  const hid = useId()
  const tracks = captionTracks(doc)
  const track = tracks.find((t) => t.id === trackId) ?? tracks[0] ?? null
  const setTrackId = onTrackId
  const fps = doc.settings.fps
  const [uploaded, setUploaded] = useState<Media[]>([])
  const subtitles = useMemo(() => {
    const all = [...projectMedia.filter((m) => m.media_type === 'subtitle'), ...uploaded]
    return all.filter((m, i) => all.findIndex((x) => x.id === m.id) === i)
  }, [projectMedia, uploaded])
  const [pick, setPick] = useState('')
  const [busy, setBusy] = useState(false)
  const [importErr, setImportErr] = useState<string | null>(null)
  const [parsed, setParsed] = useState<ParsedCaptions | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const [scrollTop, setScrollTop] = useState(0)
  // Ticked captions (for Delete selected) belong to one track: another track starts with none.
  const [ticks, setTicks] = useState<{ track: string | null; ids: Set<string>; anchor: number | null }>(
    () => ({ track: null, ids: new Set(), anchor: null }))
  const allRef = useRef<HTMLInputElement>(null)
  const cueIds = track?.cues.map((c) => c.id) ?? []
  const checked = ticks.track === track?.id ? ticks.ids : new Set<string>()
  const ticked = liveChecks(checked, cueIds)
  const tickState = allState(ticked.length, cueIds.length)
  const setChecked = (ids: Set<string>, anchor: number | null = null) => setTicks({ track: track?.id ?? null, ids, anchor })
  useEffect(() => { if (allRef.current) allRef.current.indeterminate = tickState === 'some' })

  // Follow the selection: a cue selected on the timeline scrolls into the list.
  const selCue = track?.cues.findIndex((c) => selection.includes(c.id)) ?? -1
  useEffect(() => {
    const el = listRef.current
    if (!el || selCue < 0) return
    const top = selCue * ROW_H
    if (top < el.scrollTop || top + ROW_H > el.scrollTop + el.clientHeight) el.scrollTop = Math.max(0, top - ROW_H)
  }, [selCue])

  // Open a caption (double-click on the timeline, or E): the page has already chosen its track and selected it.
  // Scroll the virtualised list to its row, wait until the row is drawn, then bring it into view and edit its text.
  const openIndex = openCue && track ? track.cues.findIndex((c) => c.id === openCue.id) : -1
  useEffect(() => {
    if (!openCue || openIndex < 0) return
    const el = listRef.current
    if (el) el.scrollTop = Math.max(0, openIndex * ROW_H - ROW_H / 2)
    let frames = 0, raf = 0
    const tryFocus = () => {
      const ta = document.querySelector<HTMLTextAreaElement>(`[data-cue-row="${CSS.escape(openCue.id)}"] textarea`)
      if (ta) {
        ta.closest<HTMLElement>('[data-cue-row]')?.scrollIntoView({ block: 'nearest' })
        ta.focus({ preventScroll: true })
        ta.setSelectionRange(ta.value.length, ta.value.length)
        return
      }
      if (++frames < 30) raf = requestAnimationFrame(tryFocus)
    }
    raf = requestAnimationFrame(tryFocus)
    return () => cancelAnimationFrame(raf)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per request (openCue.n), after its track is shown
  }, [openCue?.n, openIndex >= 0])

  // A caption selected on the timeline but on another track than the one shown here.
  const elsewhere = track && selection.length === 1 && !track.cues.some((c) => c.id === selection[0])
    ? tracks.find((t) => t.cues.some((c) => c.id === selection[0])) ?? null : null

  if (!track) {
    return (
      <div className="cap-editor">
        <p className="small muted">This sequence has no caption track.</p>
        <Button size="sm" onClick={() => onCommit(addCaptionTrack(doc))}><Plus size={13} /> Add a caption track</Button>
      </div>
    )
  }

  const parse = async (mediaId: string) => {
    setBusy(true); setImportErr(null)
    try {
      setParsed(await api.parseCaptions(sequenceId, mediaId))
    } catch (e) {
      const line = e instanceof ApiError && typeof e.body.line === 'number' ? ` (line ${e.body.line})` : ''
      setImportErr(`${e instanceof Error ? e.message : String(e)}${line}. Nothing was imported.`)
    } finally { setBusy(false) }
  }
  const upload = async (file: File) => {
    setBusy(true); setImportErr(null)
    try {
      const r = await api.uploadMedia(projectId, file)
      setUploaded((u) => [...u, r.media]); setPick(r.media.id); onMediaAdded?.()
      setBusy(false)
      await parse(r.media.id)
    } catch (e) {
      setImportErr(e instanceof Error ? e.message : String(e)); setBusy(false)
    }
  }
  const applyImport = (mode: 'replace' | 'offset', offsetUs: number): string | null => {
    if (!parsed) return null
    const r = mode === 'replace' ? replaceCues(doc, track.id, parsed.cues) : addCuesAtOffset(doc, track.id, parsed.cues, offsetUs)
    if (!r.ok) return r.error
    onCommit(r, { say: `Imported ${parsed.cues.length} captions` })
    const name = parsed.name ?? 'a subtitle file'
    setParsed(null)
    void onCheckpoint(`Captions imported from ${name}`.slice(0, 120))
    return null
  }
  const first = Math.max(0, Math.floor(scrollTop / ROW_H) - 3)
  const last = Math.min(track.cues.length, Math.ceil((scrollTop + LIST_H) / ROW_H) + 3)
  const literalTags = track.cues.filter((c) => /<[^<>\n]*>/.test(c.text)).length

  return (
    <div className="cap-editor">
      {/* The caption track first: everything below (transcription, Generate captions, import, the list) works on it. */}
      <section className="cap-section cap-track-head field-form" aria-label="Caption track" data-testid="caption-track-head">
        <FieldRow label="Caption track" htmlFor={`${hid}-track`} help={CAPTION_TRACK_HELP} helpId={`${hid}-track-help`}
          helpTestId="help-caption-track" testId="row-caption-track">
          <select id={`${hid}-track`} aria-label="Caption track" className="select sm" value={track.id} onChange={(e) => setTrackId(e.target.value)}
            aria-describedby={`${hid}-track-help`} data-testid="caption-track-select">
            {tracks.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.cues.length}){t.locked ? ' · locked' : ''}</option>)}
          </select>
          <Button size="sm" disabled={tracks.length >= 4} title={tracks.length >= 4 ? 'At most 4 caption tracks' : 'Add another caption track (for another language)'}
            data-testid="add-caption-track"
            onClick={() => { const r = addCaptionTrack(doc); if (onCommit(r) && r.ok) setTrackId(captionTracks(r.doc).at(-1)!.id) }}>
            <Plus size={13} /> Track</Button>
        </FieldRow>
        <LanguageField key={track.id} doc={doc} track={track} onCommit={onCommit} />
        {isRegionalLang(track.language) && <div className="notice" role="status" data-testid="regional-warning"><AlertTriangle size={14} /> {REGIONAL_WARNING}.
          Japanese, Korean, Traditional Chinese and Cantonese are not fully supported: the bundled Chinese font, Noto Sans SC, is Simplified
          Chinese, so some characters use Simplified Chinese shapes and others show as boxes.</div>}
        {track.locked && <p className="small muted">“{track.name}” is locked: unlock it on the timeline to edit its captions.</p>}
        {elsewhere && (
          <p className="notice small" role="status" data-testid="cue-on-other-track">
            The selected caption is on “{elsewhere.name}”, not on “{track.name}”.{' '}
            <Button size="sm" onClick={() => onOpenCue?.(selection[0]!)}>Show it</Button></p>
        )}
      </section>
      {fonts.status === 'unavailable' && <div className="notice err" role="alert">{fonts.reason} Editing and export still work.</div>}

      {/* Appearance, then where all captions sit (owner amendment A3); the other caption tools follow. */}
      <CaptionStylePanel doc={doc} track={track} fonts={fonts} onCommit={onCommit} />
      <CaptionPositionPanel doc={doc} track={track} onCommit={onCommit} />

      <TranscribePanel doc={doc} sequenceId={sequenceId} revision={revision} saved={saved} projectMedia={projectMedia}
        track={track} onSeek={onSeek} onCommit={onCommit} onCheckpoint={onCheckpoint} />

      <section className="cap-section" aria-label="Import captions">
        <h4 className="meta-title">Import SRT or VTT</h4>
        <div className="cap-import-row">
          <select className="select sm" value={pick} onChange={(e) => setPick(e.target.value)} aria-label="Subtitle file in this project">
            <option value="">{subtitles.length ? 'Choose a subtitle file…' : 'No subtitle files in this project'}</option>
            {subtitles.map((m) => <option key={m.id} value={m.id}>{m.filename}</option>)}
          </select>
          <Button size="sm" disabled={!pick || busy || track.locked} onClick={() => void parse(pick)}>Read file</Button>
          <Button size="sm" disabled={busy || track.locked} onClick={() => fileRef.current?.click()}><FileUp size={13} /> Upload…</Button>
          <input ref={fileRef} type="file" accept=".srt,.vtt" hidden aria-label="Upload a subtitle file"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void upload(f) }} />
        </div>
        <p className="small muted">UTF-8 SRT or WebVTT, up to 2 MB. ASS/SSA import is not implemented.</p>
        {importErr && <p className="form-error" role="alert" data-testid="import-error">{importErr}</p>}
      </section>

      <section className="cap-section" aria-label="Export captions">
        <h4 className="meta-title">Export</h4>
        <div className="ci-actions">
          <a className="btn sm" href={api.captionExportUrl(sequenceId, track.id, 'srt', revision)} download data-testid="export-srt"><Download size={13} /> SRT</a>
          <a className="btn sm" href={api.captionExportUrl(sequenceId, track.id, 'vtt', revision)} download data-testid="export-vtt"><Download size={13} /> VTT</a>
        </div>
        <p className="small muted">Exports the saved revision {revision}{saved ? '' : ' (save first to include your latest changes)'}.
          {literalTags > 0 && ` ${literalTags} caption${literalTags === 1 ? ' contains' : 's contain'} text like <…>: SRT has no escaping, so some players may treat it as formatting.`}</p>
      </section>

      <section className="cap-section" aria-label="Caption list">
        <div className="cap-list-head">
          <h4 className="meta-title" data-testid="caption-list-heading">{track.name} ({track.cues.length})</h4>
          <Button size="sm" disabled={track.locked} onClick={() => onCommit(addCue(doc, track.id, playheadUs), { say: 'Caption added' })}
            data-testid="add-caption"><Plus size={13} /> Add caption at playhead</Button>
        </div>
        {track.cues.length > 0 && (
          <div className="cap-bulk" data-testid="caption-bulk">
            <label className="cap-check-all">
              <input ref={allRef} type="checkbox" checked={tickState === 'all'} disabled={track.locked}
                aria-label="Select all captions" data-testid="cue-check-all"
                onChange={() => { setChecked(tickState === 'all' ? new Set() : new Set(cueIds)) }} />
              Select all
            </label>
            <span className="small muted" aria-live="polite">{ticked.length ? `${ticked.length} selected` : ''}</span>
            {ticked.length > 0 && <>
              <Button size="sm" onClick={() => setChecked(new Set())}>Clear</Button>
              <Button size="sm" variant="danger" disabled={track.locked} data-testid="delete-checked"
                onClick={() => {
                  const n = ticked.length
                  if (onCommit(deleteCues(doc, ticked), { say: `Deleted ${n} caption${n === 1 ? '' : 's'}` })) {
                    setChecked(new Set())
                  }
                }}>
                <Trash2 size={12} /> Delete selected ({ticked.length})</Button>
            </>}
          </div>
        )}
        {track.cues.length === 0 ? (
          <p className="small muted">No captions yet. Add one at the playhead, or import an SRT or VTT file.</p>
        ) : (
          <div className="cue-list" ref={listRef} style={{ height: Math.min(LIST_H, track.cues.length * ROW_H + 8) }}
            onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)} role="list" aria-label={`Captions on ${track.name}`}>
            <div style={{ height: track.cues.length * ROW_H, position: 'relative' }}>
              {track.cues.slice(first, last).map((c, i) => (
                <div key={c.id} role="listitem" style={{ position: 'absolute', top: (first + i) * ROW_H, left: 0, right: 0 }}>
                  <CueRow doc={doc} cue={c} index={first + i} track={track} fps={fps} selected={selection.includes(c.id)}
                    checked={checked.has(c.id)}
                    onCheck={(shift) => setChecked(toggleCheck(checked, cueIds, first + i, ticks.track === track.id ? ticks.anchor : null, shift), first + i)}
                    coverage={fonts.coverage} playheadUs={playheadUs} onCommit={onCommit}
                    onSelect={(id, seek) => { if (!selection.includes(id) || selection.length > 1) onSelect([id]); if (seek) onSeek(c.start_us) }} />
                </div>
              ))}
            </div>
          </div>
        )}
      </section>
      {parsed && <ImportDialog parsed={parsed} track={track} fps={fps} onApply={applyImport} onClose={() => setParsed(null)} />}
    </div>
  )
}
