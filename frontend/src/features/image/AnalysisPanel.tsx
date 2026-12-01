import { AlertTriangle, CheckCircle2, Info, RefreshCw, ScanSearch } from 'lucide-react'
import { ErrorState, LoadingRows } from '../../components/states'
import { Button } from '../../components/ui'
import type { Finding, Severity } from '../../types/api'
import type { AnalysisState } from './useAnalysis'

const SEV: Record<Severity, { label: string; cls: string; icon: typeof Info }> = {
  major: { label: 'Fix recommended', cls: 'err', icon: AlertTriangle },
  minor: { label: 'Could improve', cls: 'warn', icon: AlertTriangle },
  info: { label: 'Note', cls: 'info', icon: Info },
  good: { label: 'Good', cls: 'ok', icon: CheckCircle2 },
}

export function FindingRow({ f }: { f: Finding }) {
  const s = SEV[f.severity]
  const Icon = s.icon
  return (
    <div className={`finding sev-${f.severity}`}>
      <Icon size={16} className="finding-icon" aria-hidden />
      <div style={{ minWidth: 0 }}>
        <div className="finding-head">
          <strong>{f.title}</strong>
          <span className={`badge ${s.cls}`}>{s.label}</span>
        </div>
        <p>{f.detail}</p>
        {(f.severity === 'major' || f.severity === 'minor') && (
          <div className="confidence" title="A heuristic estimate of how clearly the measurement passes its threshold, not a calibrated probability">
            <span>Confidence</span>
            <span className="conf-bar"><span style={{ width: `${Math.round(f.confidence * 100)}%` }} /></span>
            <span>{Math.round(f.confidence * 100)}%</span>
          </div>
        )}
      </div>
    </div>
  )
}

export function AnalysisPanel({ state, onPlan }: { state: AnalysisState; onPlan?: () => void }) {
  const { analysis, loading, running, error, run } = state
  if (loading) return <LoadingRows rows={3} height={64} />
  if (running) {
    return (
      <div className="analyzing" role="status">
        <ScanSearch size={18} /> Measuring exposure, colour, sharpness and noise…
        <LoadingRows rows={3} height={56} />
      </div>
    )
  }
  if (error) return <ErrorState message={error} onRetry={() => void run()} />
  if (!analysis) {
    return (
      <div className="state" style={{ padding: '18px 8px' }}>
        <div className="state-icon"><ScanSearch size={22} /></div>
        <h3>Analyse this image</h3>
        <p>Measures exposure, clipping, colour cast, contrast, sharpness, noise and resolution. Nothing is changed.</p>
        <Button variant="primary" onClick={() => void run()}><ScanSearch size={15} /> Analyse image</Button>
      </div>
    )
  }
  const problems = analysis.findings.filter((f) => f.severity === 'major' || f.severity === 'minor')
  const rest = analysis.findings.filter((f) => f.severity === 'info' || f.severity === 'good')
  return (
    <div style={{ display: 'grid', gap: 10 }}>
      <div className="analysis-head">
        <div>
          <strong>{analysis.summary.headline}</strong>
          <span className="small muted">{analysis.width} × {analysis.height} px · {analysis.source.format || 'image'}</span>
        </div>
        <Button size="sm" variant="ghost" onClick={() => void run(true)} aria-label="Analyse again"><RefreshCw size={14} /></Button>
      </div>
      {problems.map((f) => <FindingRow key={f.id} f={f} />)}
      {problems.length > 0 && onPlan && (
        <Button variant="primary" onClick={onPlan}>Build an edit plan from this</Button>
      )}
      {rest.length > 0 && (
        <details className="finding-more" open={problems.length === 0}>
          <summary>{problems.length ? 'What already looks good' : 'Details'} ({rest.length})</summary>
          <div style={{ display: 'grid', gap: 8, marginTop: 8 }}>
            {rest.map((f) => <FindingRow key={f.id} f={f} />)}
          </div>
        </details>
      )}
    </div>
  )
}
