// Transcription in the Captions tab (M6 S4, PHASE3_M6_PLAN.md §2.3, §3.2,
// §5.1). The engine runs in a separate process on the server; this panel
// starts it, shows its real progress (job socket events), cancels or clears
// it, lists the stored transcript with word timings, and turns it into
// proposed captions that are applied only after confirmation, as one edit
// you can undo, followed by a checkpoint.
//
// Each caption track has its own transcription (owner UI follow-up): every
// request, load and clear names the selected track (sequence_id +
// caption_track_id), so a new track starts with no transcript and no job, and
// a transcript, job or proposal of another track is never shown or applied here.
import { AlertTriangle, Ban, Captions, Loader2, Mic, Square, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { ConfirmDialog, ModalDialog } from '../../components/Dialog'
import { FieldRow } from '../../components/InfoTip'
import { Button } from '../../components/ui'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { Media } from '../../types/api'
import type { CaptionTrack, ProposedCues, Timeline, TranscriptionStatus, TranscriptSession, TranscriptState, TranscriptWord } from '../../types/video'
import { isActiveJob, isTerminal } from './analysisControls'
import { captionTracks, replaceCues } from './captionCommands'
import type { EditResult } from './commands'
import { CLIP_MOVE_WARNING, clock, languageLabel, languageName, languageNotice, timelineUsOf, transcribeSources } from './transcribeHelpers'

const SHOW_SEGMENTS = 300
// Field help, shown from the information icons (FieldRow).
const HELP = {
  file: 'The clip on the timeline whose sound is transcribed. Word times are placed where that clip sits on the timeline.',
  language: 'The language people speak in the recording. The transcript is written in that language; it is not a translation (translating captions into another language is not available).',
  languageChosen: ' A chosen language is used as given; you are warned if the speech sounds like another language.',
  model: 'Larger models are more accurate but slower. More models can be installed in the AI Model Center.',
  quality: 'Standard compares more possible wordings and is more accurate. Fast is quicker but less accurate.',
  vad: 'Finds the parts with speech first and transcribes only those, so music and silence do not turn into invented text.',
  quiet: 'Evens out loud and quiet passages first, so softer speech is less likely to be missed. Good for talks and conversations; on films with loud music or effects it can make the result worse. Only the copy sent to the recogniser changes, not your file.',
}
const LOW_P = 0.5

/** The transcript and job of one file for one caption track. State is kept with the session it belongs to:
 *  another file or track shows nothing until its own state is loaded, and a late answer for a session that is
 *  no longer shown is dropped (setStateFor). */
function useTranscript(mediaId: string | null, session: TranscriptSession | null) {
  const key = mediaId && session ? `${mediaId}|${session.sequence_id}|${session.caption_track_id}` : null
  const [entry, setEntry] = useState<{ key: string | null; state: TranscriptState | null; error: string | null }>({ key: null, state: null, error: null })
  const cur = useRef<{ key: string | null; mediaId: string | null; session: TranscriptSession | null }>({ key, mediaId, session })
  useEffect(() => { cur.current = { key, mediaId, session } })
  const load = useCallback(async () => {
    const { key: k, mediaId: mid, session: ses } = cur.current
    if (!k || !mid || !ses) return
    try {
      const s = await api.transcript(mid, ses)
      if (cur.current.key === k) setEntry({ key: k, state: s, error: null })
    } catch (e) {
      if (cur.current.key === k) setEntry((x) => ({ key: k, state: x.key === k ? x.state : null, error: e instanceof Error ? e.message : String(e) }))
    }
  }, [])
  useEffect(() => { void load() }, [key, load])
  const mine = entry.key === key
  const state = mine ? entry.state : null
  const error = mine ? entry.error : null
  /** Change the state of session `k` only if it is still the one shown. */
  const setStateFor = useCallback((k: string | null, f: TranscriptState | null | ((s: TranscriptState | null) => TranscriptState | null)) => {
    setEntry((x) => {
      if (!k || k !== cur.current.key) return x
      const prev = x.key === k ? x.state : null
      return { key: k, state: typeof f === 'function' ? f(prev) : f, error: x.key === k ? x.error : null }
    })
  }, [])
  const setState = useCallback((f: TranscriptState | null | ((s: TranscriptState | null) => TranscriptState | null)) =>
    setStateFor(cur.current.key, f), [setStateFor])
  const setErrorFor = useCallback((k: string | null, error: string | null) => setEntry((x) => {
    if (!k || k !== cur.current.key) return x
    return { key: k, state: x.key === k ? x.state : null, error }
  }), [])
  const jobId = state?.job?.id
  useEffect(() => onJobUpdate((job) => {
    if (job.type !== 'video.transcribe' || job.id !== jobId) return
    if (isTerminal(job.status)) { void load(); return }
    setState((s) => (s?.job?.id === job.id ? { ...s, job: { ...s.job, status: job.status, progress: job.progress,
      step: job.current_step, error: job.error_summary, cancel_requested: job.cancel_requested || s.job.cancel_requested } } : s))
  }), [jobId, load, setState])
  return { key, state, setState, setStateFor, error, setErrorFor, reload: load }
}

function Word({ w, onSeek }: { w: TranscriptWord; onSeek: ((s: number) => void) | null }) {
  const low = w.p < LOW_P
  const title = `${clock(w.start)}.${String(Math.floor((w.start % 1) * 10))} · probability ${w.p.toFixed(2)}${low ? ' (uncertain)' : ''}`
  if (!onSeek) return <span className={`tw${low ? ' low' : ''}`} title={title}>{w.word}</span>
  return <button type="button" className={`tw${low ? ' low' : ''}`} title={`${title} · show this moment`} onClick={() => onSeek(w.start)}>{w.word}</button>
}

function GenerateDialog({ proposed, track, languageWarning, onApply, onClose }: {
  proposed: ProposedCues; track: CaptionTrack; languageWarning: string | null; onApply: () => string | null; onClose: () => void
}) {
  const [error, setError] = useState<string | null>(null)
  const counts: Record<string, number> = {}
  for (const r of proposed.report) counts[r.code] = (counts[r.code] ?? 0) + 1
  const LABEL: Record<string, string> = {
    chars: 'do not fit the line limits', short: 'are shorter than the minimum time', long: 'are longer than the maximum time',
    cps: 'read faster than the characters-per-second limit', uncertain_join: 'touch an uncertain join in the transcript',
    dropped: 'words could not be captioned (clip too short)',
  }
  return (
    <ModalDialog label="Captions from transcript" onEscape={onClose} className="cap-import" initial="button.btn-primary">
      <h2>Captions from the transcript</h2>
      <p className="muted" data-testid="generate-summary">{proposed.stats.cues} caption{proposed.stats.cues === 1 ? '' : 's'} from
        {' '}{proposed.stats.words_used} of {proposed.stats.words} words in {proposed.stats.clips} clip{proposed.stats.clips === 1 ? '' : 's'} ·
        {' '}up to {proposed.rules.max_lines} line{proposed.rules.max_lines === 1 ? '' : 's'} of {proposed.rules.max_chars_per_line} characters,
        {' '}{proposed.rules.min_s}–{proposed.rules.max_s} s, {proposed.rules.max_cps} characters/s.</p>
      <p className="notice warn small" role="note" data-testid="generate-clip-warning">
        <AlertTriangle size={13} aria-hidden="true" /> <span>{CLIP_MOVE_WARNING}</span></p>
      {languageWarning && (
        <p className="notice warn small" role="note" data-testid="generate-language-warning">
          <AlertTriangle size={13} aria-hidden="true" /> <span>{languageWarning}</span></p>
      )}
      <p className="muted" data-testid="generate-destination-dialog">Destination: <strong>{track.name}</strong>. Nothing is changed until you apply it. Applying replaces the
        {track.cues.length ? ` ${track.cues.length} captions now in` : ' (empty)'} “{track.name}”; it is one edit you can undo, saved as a checkpoint.
        Words outside the clips on the timeline are left out.</p>
      <h3 className="kbd-help-sub">Report</h3>
      {proposed.report.length ? (
        <>
          <ul className="kbd-help-list small">
            {Object.entries(counts).map(([code, n]) => <li key={code}>{n} {code === 'dropped' ? 'times' : `caption${n === 1 ? '' : 's'}`} {LABEL[code] ?? code}</li>)}
          </ul>
          <details className="small"><summary>Every item ({proposed.report.length})</summary>
            <ul className="kbd-help-list small gen-report" data-testid="generate-report">
              {proposed.report.slice(0, 500).map((r, i) => <li key={i}>{r.message}</li>)}
            </ul>
          </details>
        </>
      ) : <p className="small muted" data-testid="generate-report">Every caption meets the rules.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="dialog-actions">
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" disabled={track.locked || !proposed.cues.length} onClick={() => setError(onApply())}>
          {track.cues.length ? 'Replace captions' : 'Add captions'}</Button>
      </div>
    </ModalDialog>
  )
}

export function TranscribePanel({ doc, sequenceId, revision, saved, projectMedia, track, onSeek, onCommit, onCheckpoint }: {
  doc: Timeline; sequenceId: string; revision: number; saved: boolean; projectMedia: Media[]; track: CaptionTrack | null
  onSeek: (us: number) => void
  onCommit: (r: EditResult, opts?: { group?: string; say?: string }) => boolean
  onCheckpoint: (label: string) => Promise<void>
}) {
  const [status, setStatus] = useState<TranscriptionStatus | null>(null)
  const [statusErr, setStatusErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    api.transcription().then((s) => { if (live) setStatus(s) }).catch((e) => { if (live) setStatusErr(e instanceof Error ? e.message : String(e)) })
    return () => { live = false }
  }, [])
  const sources = useMemo(() => transcribeSources(doc, projectMedia), [doc, projectMedia])
  const [srcKey, setSrcKey] = useState('')
  const src = sources.find((x) => x.key === srcKey) ?? sources[0] ?? null
  const session = useMemo<TranscriptSession | null>(() => (track ? { sequence_id: sequenceId, caption_track_id: track.id } : null),
    [sequenceId, track?.id])  // eslint-disable-line react-hooks/exhaustive-deps -- the session is the track's id, not its contents
  const { key: sessionKey, state, setState, setStateFor, error, setErrorFor, reload } = useTranscript(src?.media.id ?? null, session)
  const setError = (e: string | null) => setErrorFor(sessionKey, e)
  const fid = useId()

  const engine = status?.engines.find((e) => e.id === 'faster-whisper' && e.usable) ?? status?.engines.find((e) => e.usable) ?? null
  const installed = (status?.models ?? []).filter((m) => m.installed && m.engine === (engine?.id ?? 'faster-whisper'))
  const [model, setModel] = useState('')
  const chosenModel = installed.find((m) => m.name === model) ?? installed.find((m) => m.default) ?? installed[0] ?? null
  const [language, setLanguage] = useState('auto')
  const [quality, setQuality] = useState<'standard' | 'fast'>('standard')
  const [vad, setVad] = useState(true)
  const [quiet, setQuiet] = useState(false)
  const [confirmClear, setConfirmClear] = useState(false)
  const [busy, setBusy] = useState(false)
  // The proposal remembers the caption track it was made for: Apply always writes there, even if the selected
  // track changes while the proposal is being made.
  const [proposed, setProposed] = useState<(ProposedCues & { trackId: string }) | null>(null)
  const [showAll, setShowAll] = useState(false)
  // Another track (or file) is another session: nothing of the previous one's view carries over.
  const [shownKey, setShownKey] = useState(sessionKey)
  if (shownKey !== sessionKey) { setShownKey(sessionKey); setShowAll(false); setConfirmClear(false); setProposed(null) }

  const sessionKeyRef = useRef(sessionKey)
  useEffect(() => { sessionKeyRef.current = sessionKey })
  const job = state?.job ?? null
  const active = isActiveJob(job)
  const transcript = state?.transcript ?? null
  const ready = status?.status === 'available' || status?.status === 'untested'

  const start = async (lang: string = language) => {
    if (!src || !engine || !chosenModel || !session) return
    const k = sessionKey
    setBusy(true); setErrorFor(k, null)
    try {
      const r = await api.transcribe(src.media.id, { engine: engine.id, model: chosenModel.name, language: lang, quality,
        vad_filter: vad, quiet_speech: quiet, ...session })
      setStateFor(k, (s) => ({ transcript: r.transcript ?? s?.transcript ?? null, job: r.job }))
    } catch (e) { setErrorFor(k, e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  const cancel = async () => {
    if (!job || !active) return
    setState((s) => (s?.job ? { ...s, job: { ...s.job, cancel_requested: true } } : s))
    try {
      const r = await api.cancelJob(job.id)
      if (isTerminal(r.status)) void reload()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); void reload() }
  }
  const clear = async () => {
    if (!src || !session) return
    const k = sessionKey
    const r = await api.clearTranscript(src.media.id, session)
    setStateFor(k, { transcript: null, job: r.job })
  }
  const generate = async () => {
    if (!src || !track || !transcript) return
    const k = sessionKey
    setBusy(true); setErrorFor(k, null)
    const trackId = track.id
    try {
      // The transcript shown here, which the server checks belongs to this track.
      const p = await api.captionsFromTranscript(sequenceId, { base_revision: revision, audio_track_id: src.track.id,
        caption_track_id: trackId, media_id: src.media.id, rules: null, transcript_id: transcript.id })
      if (k === sessionKeyRef.current) setProposed({ ...p, trackId })
    } catch (e) { setErrorFor(k, e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  const apply = (): string | null => {
    const dest = proposed ? captionTracks(doc).find((t) => t.id === proposed.trackId) : null
    if (!proposed || !dest) return proposed ? 'That caption track no longer exists. Close this and generate the captions again.' : null
    if (proposed.revision !== revision || !saved) return 'The sequence changed after these captions were made. Close this and generate them again.'
    const r = replaceCues(doc, dest.id, proposed.cues)
    if (!r.ok) return r.error
    onCommit(r, { say: `Added ${proposed.cues.length} captions to ${dest.name}` })
    setProposed(null)
    void onCheckpoint('Captions from transcript')
    return null
  }
  const proposedTrack = proposed ? captionTracks(doc).find((t) => t.id === proposed.trackId) ?? null : null
  const seek = src ? (s: number) => { const us = timelineUsOf(src.track, src.media.id, s); if (us != null) onSeek(us) } : null

  const label = status ? (status.status === 'available' ? 'Available' : status.status === 'untested' ? 'Untested' : 'Unavailable') : '…'
  const res = transcript?.result
  const segs = res?.segments ?? []
  const notice = languageNotice(res?.language_check)
  const switchLanguage = (code: string) => { setLanguage(code); void start(code) }
  const check = res?.language_check
  return (
    <section className="cap-transcribe" aria-label="Transcription">
      <div className={`cap-asr notice${status?.status === 'available' ? ' ok' : ''}`} role="status" data-testid="asr-status">
        {status?.status === 'available' ? <Mic size={14} aria-hidden="true" /> : <AlertTriangle size={14} aria-hidden="true" />}
        <span><strong>Speech-to-text: {label}.</strong>{' '}
          {statusErr ? statusErr
            : status?.status === 'available' ? `faster-whisper ${status.engines[0]?.versions['faster-whisper'] ?? ''} on this computer; nothing is sent anywhere.`
            : status?.reason ?? ''}
          {status && status.status !== 'available' && ' Importing, editing and exporting captions do not need it.'}</span>
      </div>

      {ready && (
        sources.length === 0 ? <p className="small muted">Put a video or audio clip with sound on an audio track to transcribe it.</p> : (
          <div className="transcribe-form field-form">
            <FieldRow label="File" htmlFor={`${fid}-file`} help={HELP.file} helpId={`${fid}-file-help`} helpTestId="help-file" testId="row-file">
              <select id={`${fid}-file`} aria-label="File to transcribe" className="select sm" value={src?.key ?? ''} onChange={(e) => { setSrcKey(e.target.value); setShowAll(false) }}
                aria-describedby={`${fid}-file-help`} data-testid="asr-file">
                {sources.map((x) => <option key={x.key} value={x.key}>{x.media.filename ?? x.media.id} · {x.track.name}</option>)}
              </select></FieldRow>
            <FieldRow label="Spoken language" htmlFor={`${fid}-lang`} help={<>{HELP.language}{language !== 'auto' && HELP.languageChosen}</>}
              helpId={`${fid}-lang-help`} helpTestId="asr-language-hint" testId="row-spoken-language">
              <select id={`${fid}-lang`} aria-label="Spoken language" className="select sm" value={language} onChange={(e) => setLanguage(e.target.value)}
                aria-describedby={`${fid}-lang-help`} data-testid="asr-language">
                <option value="auto">Detect automatically</option>
                {(status?.languages ?? []).map((c) => <option key={c} value={c}>{languageName(c)}</option>)}
              </select></FieldRow>
            <FieldRow label="Model" htmlFor={`${fid}-model`} help={HELP.model} helpId={`${fid}-model-help`} helpTestId="help-model" testId="row-model">
              <select id={`${fid}-model`} aria-label="Whisper model" className="select sm" value={chosenModel?.name ?? ''} onChange={(e) => setModel(e.target.value)}
                aria-describedby={`${fid}-model-help`} data-testid="asr-model">
                {installed.map((m) => <option key={m.name} value={m.name}>{m.title}{m.default ? ' (default)' : ''}{m.minutes_per_10 != null ? ` · about ${m.minutes_per_10} min per 10 min` : ''}</option>)}
              </select></FieldRow>
            <FieldRow label="Quality" labelId={`${fid}-q`} help={HELP.quality} helpId={`${fid}-q-help`} helpTestId="help-quality" testId="row-quality">
              <div role="radiogroup" aria-labelledby={`${fid}-q`} aria-describedby={`${fid}-q-help`} className="field-radios">
                <label className="check-row"><input type="radio" name="asr-quality" checked={quality === 'standard'} onChange={() => setQuality('standard')} /> Standard</label>
                <label className="check-row"><input type="radio" name="asr-quality" checked={quality === 'fast'} onChange={() => setQuality('fast')} /> Fast (less accurate)</label>
              </div></FieldRow>
            <FieldRow label="Skip parts without speech" htmlFor={`${fid}-vad`} help={HELP.vad} helpId={`${fid}-vad-help`} helpTestId="help-vad" testId="row-vad">
              <input id={`${fid}-vad`} type="checkbox" checked={vad} onChange={(e) => setVad(e.target.checked)} aria-describedby={`${fid}-vad-help`}
                data-testid="asr-vad" /></FieldRow>
            <FieldRow label="Include quiet speech" htmlFor={`${fid}-quiet`} help={HELP.quiet} helpId={`${fid}-quiet-help`} helpTestId="asr-quiet-hint" testId="row-quiet">
              <input id={`${fid}-quiet`} type="checkbox" checked={quiet} onChange={(e) => setQuiet(e.target.checked)}
                data-testid="asr-quiet" aria-describedby={`${fid}-quiet-help`} /></FieldRow>
            {status?.status === 'untested' && <p className="small warn"><AlertTriangle size={12} /> {status.reason}</p>}
            {!active && (
              <div className="transcribe-start-row">
                <Button size="sm" variant="primary" onClick={() => void start()} disabled={busy || !engine || !chosenModel || !session} data-testid="transcribe-start">
                  <Mic size={13} /> {transcript ? 'Transcribe again' : 'Transcribe'}</Button>
                {track && !transcript && !job && <span className="small muted" data-testid="transcribe-fresh">No transcript for “{track.name}” yet.</span>}
              </div>
            )}
          </div>
        )
      )}

      {active && job && (
        <div className="analysis-running" role="status" data-testid="transcribe-progress">
          <span className="prep-inline">
            <Loader2 size={13} className="spin" />
            {job.cancel_requested ? 'Cancelling…' : `${job.status === 'queued' ? 'Waiting to start' : job.step ?? 'Transcribing'} · ${Math.round(job.progress)}%`}
          </span>
          <Button size="sm" variant="danger" onClick={() => void cancel()} disabled={job.cancel_requested}>
            <Square size={12} /> {job.cancel_requested ? 'Cancelling…' : 'Cancel transcription'}</Button>
        </div>
      )}
      {job?.status === 'cancelled' && !active && (
        <p className="analysis-cancelled" role="status"><Ban size={13} /> Transcription cancelled. Nothing new was saved{transcript ? '; the transcript below is unchanged' : ''}.</p>
      )}
      {(job?.status === 'failed' || job?.status === 'interrupted') && (
        <p className="form-error" role="alert"><AlertTriangle size={13} /> Transcription {job.status}{job.error ? `: ${job.error}` : ''}.</p>
      )}
      {error && <p className="form-error" role="alert"><AlertTriangle size={13} /> {error}</p>}

      {transcript && res && (
        <div className="transcript" data-testid="transcript">
          {notice && (
            <div className={`notice ${notice.kind === 'mismatch' ? 'warn' : 'info'} small lang-notice`} role={notice.kind === 'mismatch' ? 'alert' : 'status'}
              data-testid={notice.kind === 'mismatch' ? 'language-mismatch' : 'language-uncertain'}>
              <AlertTriangle size={13} aria-hidden="true" />
              <span>{notice.text}</span>
              {!active && (
                <Button size="sm" variant={notice.kind === 'mismatch' ? 'primary' : undefined} onClick={() => switchLanguage(notice.detected)}
                  disabled={busy} data-testid="use-detected-language">
                  {notice.kind === 'mismatch' ? 'Use detected language' : `Transcribe as ${languageLabel(notice.detected)}`}</Button>
              )}
            </div>
          )}
          <p className="small muted">
            {res.language ? languageName(res.language) : 'No speech'}{res.language_probability != null ? ` (detected, ${Math.round(res.language_probability * 100)}%)` : ''}
            {check?.status === 'match' && check.probability != null ? ` (chosen; the speech sounds like it, ${Math.round(check.probability * 100)}%)` : ''}
            {check?.status === 'not_checked' && res.requested_language !== 'auto' ? ' (chosen; too little speech to check it)' : ''}
            {res.quiet_speech ? ' · quiet speech included' : ''}
            {res.chinese_script === 'simplified' ? <span data-testid="chinese-script" title="Whisper writes Mandarin in Traditional or Simplified characters unpredictably; AI Kinz writes it in Simplified. Only the characters change, not the words or their timing."> · Simplified characters</span> : null}
            {' '}· {res.stats.words} words · {transcript.model} · {res.beam_size === 1 ? 'Fast' : 'Standard'} · took {res.stats.wall_s} s
            {res.untested_combination ? ' · untested combination' : ''}. Words with a probability below {LOW_P} are underlined; select a word to show that moment.
          </p>
          {res.summary.uncertain_boundaries > 0 && (
            <ul className="transcript-flags small" data-testid="transcript-flags">
              {res.summary.boundaries.map((b, i) => <li key={i}><AlertTriangle size={12} /> {b.message}</li>)}
            </ul>
          )}
          {segs.length === 0 ? <p className="small muted">No speech was found.</p> : (
            <ol className="transcript-segs">
              {(showAll ? segs : segs.slice(0, SHOW_SEGMENTS)).map((s, i) => (
                <li key={i} className="tseg">
                  <button type="button" className="tseg-time small muted" onClick={() => seek?.(s.start)} title="Show this moment">{clock(s.start)}</button>
                  <span className="tseg-text">{s.words.map((w, j) => <Word key={j} w={w} onSeek={seek} />)}</span>
                </li>
              ))}
            </ol>
          )}
          {!showAll && segs.length > SHOW_SEGMENTS && <Button size="sm" onClick={() => setShowAll(true)}>Show all {segs.length} segments</Button>}
          <div className="transcript-actions">
            <Button size="sm" variant="primary" onClick={() => void generate()} disabled={busy || !track || track.locked || !saved || !segs.length}
              title={!saved ? 'Waiting for the sequence to save' : undefined} data-testid="generate-captions">
              <Captions size={13} /> Generate captions</Button>
            {track && <span className="small muted" data-testid="generate-destination">Into “{track.name}” ({track.cues.length} caption{track.cues.length === 1 ? '' : 's'} now)</span>}
            <Button size="sm" onClick={() => setConfirmClear(true)} data-testid="transcript-clear"><Trash2 size={13} /> Clear transcript</Button>
          </div>
        </div>
      )}
      {!transcript && active && (
        <div className="transcript-actions">
          <Button size="sm" onClick={() => setConfirmClear(true)} data-testid="transcript-clear"><Trash2 size={13} /> Clear transcript</Button>
        </div>
      )}
      {confirmClear && src && (
        <ConfirmDialog title={`Clear the transcript of “${src.media.filename ?? 'this file'}”?`} confirmLabel="Clear transcript" danger
          onConfirm={clear} onClose={() => setConfirmClear(false)}
          message={<>
            <p>This deletes the stored transcript of this file{active ? ' and stops the transcription that is running' : ''}.</p>
            <p>The file itself and your captions are not touched. You can transcribe it again at any time.</p>
          </>} />
      )}
      {proposed && proposedTrack && <GenerateDialog proposed={proposed} track={proposedTrack} languageWarning={notice?.kind === 'mismatch' ? notice.text : null}
        onApply={apply} onClose={() => setProposed(null)} />}
    </section>
  )
}
