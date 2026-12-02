import { AlertTriangle, Ban, CheckCircle2, Info, Loader2, RefreshCw, ScanSearch, Square, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { ConfirmDialog } from '../../components/Dialog'
import { Button } from '../../components/ui'
import type { AnalysisFinding, AnalysisState, FindingSeverity } from '../../types/video'
import { analysisPhase } from './analysisControls'

const SEV_LABEL: Record<FindingSeverity, string> = { major: 'Major', minor: 'Minor', info: 'Info', good: 'OK' }

function clock(s: number): string {
  const m = Math.floor(s / 60)
  const r = s - m * 60
  return `${m}:${r.toFixed(1).padStart(4, '0')}`
}

function metricText(f: AnalysisFinding): string | null {
  const { value, threshold, unit, compare } = f.metric
  if (value == null || value === '' || typeof value === 'string') return null
  const v = typeof value === 'number' ? Math.round(value * 100) / 100 : value
  const t = threshold == null ? '' : ` · threshold ${compare ?? ''} ${threshold}`
  const snr = f.metric.snr_db != null ? ` · signal ${f.metric.snr_db} dB above the noise (threshold ${f.metric.snr_threshold} dB)` : ''
  return `Measured ${v} ${unit ?? ''}${t}${snr}`
}

function FindingRow({ f, onSeek }: { f: AnalysisFinding; onSeek: (s: number) => void }) {
  const metric = metricText(f)
  const ranges = f.ranges.filter(([s, e]) => e > s || f.id === 'scenes').slice(0, 12)
  const whole = f.ranges.length === 1 && f.ranges[0]![0] === 0 && f.ranges[0]![1] > 0 && f.id !== 'scenes' && f.ranges[0]![1] - f.ranges[0]![0] > 0
  return (
    <li className={`finding sev-${f.severity}`}>
      <div className="finding-head">
        <span className={`sev-badge sev-${f.severity}`}>{SEV_LABEL[f.severity]}</span>
        <strong>{f.title}</strong>
      </div>
      <p className="small">{f.detail}</p>
      {metric && <p className="small muted">{metric}</p>}
      {ranges.length > 0 && !(whole && ['too_quiet', 'too_loud', 'true_peak', 'loudness_range', 'noise', 'letterbox'].includes(f.id)) && (
        <div className="finding-ranges" aria-label={`Times for ${f.title}`}>
          {ranges.map(([s, e], i) => (
            <button key={i} type="button" className="range-chip" onClick={() => onSeek(s)}
              title="Show this moment">{f.id === 'scenes' ? clock(s) : `${clock(s)}–${clock(e)}`}</button>
          ))}
          {f.range_count > ranges.length && <span className="small muted">+{f.range_count - ranges.length} more</span>}
        </div>
      )}
      {f.severity !== 'good' && (
        <p className="small muted finding-conf">Heuristic confidence {f.confidence.toFixed(2)} (a rule of thumb, not a probability)</p>
      )}
    </li>
  )
}

/**
 * The Analyze tab (plan §6): run an analysis of one video or audio file and
 * show its findings with measured values, thresholds, time ranges and a
 * heuristic confidence. Everything here is signal measurement plus rules,
 * except speech detection with Silero VAD when it is installed.
 */
export function AnalysisPanel({ name, mediaType, state, error, onAnalyze, onCancel, onClear, onSeek, seekHint }: {
  name: string
  mediaType: string
  state: AnalysisState | undefined
  error: string | undefined
  onAnalyze: (force: boolean) => void
  onCancel: () => void
  onClear: () => Promise<void>
  onSeek: (seconds: number) => void
  seekHint: string
}) {
  const [confirmClear, setConfirmClear] = useState(false)
  if (mediaType !== 'video' && mediaType !== 'audio') {
    return <p className="small muted">Analysis works on video and audio files. Select one in the media bin or on the timeline.</p>
  }
  const a = state?.analysis ?? null
  const job = state?.job ?? null
  const phase = analysisPhase(state)
  const active = phase === 'active' || phase === 'cancelling'
  const speech = state?.speech_detection
  return (
    <div className="analysis-panel">
      <div className="analysis-head">
        <h4 className="meta-title"><ScanSearch size={15} /> {name}</h4>
        {!active && (
          <Button size="sm" variant={a ? undefined : 'primary'} onClick={() => onAnalyze(!!a)} disabled={!state}>
            {a ? <><RefreshCw size={13} /> Analyse again</> : <><ScanSearch size={13} /> Analyse</>}
          </Button>
        )}
      </div>
      {active && job && (
        <div className="analysis-running" role="status">
          <span className="prep-inline">
            <Loader2 size={13} className="spin" />
            {phase === 'cancelling' ? 'Cancelling…' : `${job.status === 'queued' ? 'Waiting to start' : job.step ?? 'Analysing'} · ${Math.round(job.progress)}%`}
          </span>
          <Button size="sm" variant="danger" onClick={onCancel} disabled={phase === 'cancelling'}>
            <Square size={12} /> {phase === 'cancelling' ? 'Cancelling…' : 'Cancel analysis'}
          </Button>
        </div>
      )}
      {phase === 'cancelled' && (
        <p className="analysis-cancelled" role="status">
          <Ban size={13} /> Analysis cancelled. Nothing new was saved{a ? '; the earlier result below is unchanged' : ''}.
          {' '}Choose {a ? 'Analyse again' : 'Analyse'} to run it again.
        </p>
      )}
      {(phase === 'failed' || phase === 'interrupted') && job && (
        <p className="form-error" role="alert"><AlertTriangle size={13} /> Analysis {job.status}{job.error ? `: ${job.error}` : ''}.</p>
      )}
      {error && <p className="form-error" role="alert"><AlertTriangle size={13} /> {error}</p>}
      {!a && !active && state && (
        <p className="small muted">
          Measures scenes, black and frozen picture, letterboxing, camera shake, silences, loudness, noise, clipping
          and {speech?.installed ? 'speech (Silero VAD)' : 'sound vs. quiet (energy-based; install Silero VAD in the Model Center for speech detection)'}.
        </p>
      )}
      {a && !active && (
        <div className="analysis-clear">
          <Button size="sm" onClick={() => setConfirmClear(true)}><Trash2 size={13} /> Clear analysis</Button>
        </div>
      )}
      {confirmClear && (
        <ConfirmDialog title={`Clear the analysis of “${name}”?`} confirmLabel="Clear analysis" danger
          onConfirm={onClear} onClose={() => setConfirmClear(false)}
          message={<>
            <p>This removes the saved analysis results for this file: the findings here and its marks on the timeline.</p>
            <p>The original video is not touched, and neither are its preview copy, your sequences or Auto Edit plans.
              You can run Analyse again at any time to measure it again.</p>
          </>} />
      )}
      {a && (
        <>
          <p className={`analysis-summary ${a.summary.major ? 'bad' : a.summary.issues ? 'warn' : 'ok'}`}>
            {a.summary.issues ? <AlertTriangle size={15} /> : <CheckCircle2 size={15} />} {a.summary.headline}
          </p>
          <p className="small muted">
            Picture measured on the {a.ran_on.picture === 'proxy' ? 'preview copy' : a.ran_on.picture ?? '—'}, sound on
            the {a.ran_on.sound ?? '—'}. {a.speech_engine && a.speech_engine !== 'energy' ? `Speech: ${a.speech_engine}.` : a.speech_engine ? 'Speech is not detected (no Silero VAD); sound vs. quiet is energy-based.' : ''}
            {' '}Took {a.timings.total_s ?? '?'} s. {seekHint}
          </p>
          <ul className="finding-list">
            {a.findings.map((f) => <FindingRow key={f.id} f={f} onSeek={onSeek} />)}
          </ul>
          <p className="small muted"><Info size={12} /> {a.note}</p>
        </>
      )}
    </div>
  )
}
