import { Cpu, Download, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ErrorState, LoadingRows, UnavailableNotice } from '../../components/states'
import { Button, Card, CapabilityBadge, PageHeading, ProgressBar, Tabs } from '../../components/ui'
import { formatBytes } from '../../lib/format'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import type { ModelStatus } from '../../types/api'

/** Small allow-listed models AI Kinz can download and verify (SHA-256). */
function ModelsCard({ onInstalled }: { onInstalled: () => void }) {
  const list = useAsync(() => api.models(), [])
  const [error, setError] = useState<string | null>(null)
  const models = list.data?.models ?? []
  const downloading = models.some((m) => m.state === 'downloading')
  const { reload } = list

  // Poll only while a download is running.
  useEffect(() => {
    if (!downloading) return
    const t = window.setInterval(reload, 700)
    return () => window.clearInterval(t)
  }, [downloading, reload])

  // Re-check capabilities when a download finishes (not on first load).
  const installedCount = list.data ? models.filter((m) => m.installed).length : null
  const seen = useRef<number | null>(null)
  useEffect(() => {
    if (installedCount === null) return
    if (seen.current !== null && installedCount > seen.current) onInstalled()
    seen.current = installedCount
  }, [installedCount, onInstalled])

  async function start(m: ModelStatus) {
    setError(null)
    try {
      await api.downloadModel(m.name)
      reload()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  async function removeOld(m: ModelStatus) {
    setError(null)
    try {
      await api.removeSupersededModel(m.name)
      reload()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <Card title={<><Download size={17} /> Downloadable models</>}>
      {list.loading && !list.data ? <LoadingRows rows={1} height={48} />
        : list.error ? <ErrorState message={list.error} onRetry={reload} />
        : (
          <div style={{ display: 'grid', gap: 10 }}>
            {models.map((m) => (
              <div key={m.name} className="provider-row">
                <div style={{ display: 'grid', gap: 4 }}>
                  <strong>{m.title}{m.default ? ' (default)' : ''}</strong>
                  <span className="small muted">{m.purpose} {formatBytes(m.size_bytes)} · {m.license}</span>
                  {m.digest && <span className="small muted" title={m.digest}>Fingerprint {m.digest.slice(0, 16)}…</span>}
                  {!!m.superseded?.length && (
                    <span className="small muted" data-testid={`superseded-${m.name}`}>
                      Older copy not used: {m.superseded.join(', ')}{' '}
                      <Button size="sm" onClick={() => removeOld(m)}>Remove</Button>
                    </span>
                  )}
                  {m.state === 'downloading' && <ProgressBar value={m.progress} label={`Downloading ${m.title}`} />}
                  {m.state === 'failed' && <span className="form-error">{m.error}</span>}
                </div>
                {m.installed ? <span className="badge ok">Installed</span>
                  : <Button size="sm" variant="primary" disabled={m.state === 'downloading'} onClick={() => start(m)}>
                      <Download size={14} /> {m.state === 'downloading' ? 'Downloading…' : m.state === 'failed' ? 'Try again' : 'Download'}
                    </Button>}
              </div>
            ))}
            {error && <div className="form-error" role="alert">{error}</div>}
            <p className="small muted">
              Downloads come only from the model's official source, are checked against a known SHA-256 fingerprint,
              and are saved in your AI Kinz data folder. Nothing downloads without your click.
            </p>
          </div>
        )}
    </Card>
  )
}

type Cat = 'all' | 'engine' | 'image' | 'video' | 'generation' | 'analysis' | 'runtime'

export default function ModelCenterPage() {
  const [refresh, setRefresh] = useState(0)
  const recheck = useCallback(() => setRefresh((r) => r + 1), [])
  const [cat, setCat] = useState<Cat>('all')
  const report = useAsync(() => api.capabilities(refresh > 0), [refresh])
  const caps = report.data?.capabilities ?? []
  const shown = cat === 'all' ? caps : caps.filter((c) => c.category === cat)
  const hw = report.data?.hardware

  return (
    <div className="page">
      <PageHeading title="AI Model Center" subtitle="What is really installed and working on this computer."
        actions={<Button onClick={() => setRefresh((r) => r + 1)} disabled={report.loading}><RefreshCw size={15} /> Re-check</Button>} />
      <UnavailableNotice tone="info" title="Large models are installed outside the app">
        Small verified models, including the Whisper speech-to-text models, can be downloaded below. The speech-to-text
        engine itself is installed from <code>requirements-asr.lock.txt</code>; large optional components (PyTorch,
        Real-ESRGAN, Stable Diffusion) from <code>requirements-ai.txt</code>.
      </UnavailableNotice>
      <ModelsCard onInstalled={recheck} />
      <div className="split">
        <Card>
          <Tabs label="Category" value={cat} onChange={setCat} tabs={[
            { id: 'all', label: 'All' }, { id: 'engine', label: 'Engines' }, { id: 'image', label: 'Image' },
            { id: 'video', label: 'Video' }, { id: 'generation', label: 'Generation' },
            { id: 'analysis', label: 'Analysis' }, { id: 'runtime', label: 'Runtime' },
          ]} />
          {report.loading ? <div style={{ marginTop: 12 }}><LoadingRows rows={6} height={36} /></div>
            : report.error ? <ErrorState message={report.error} onRetry={report.reload} />
            : (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Capability</th><th>Status</th><th>Details</th></tr></thead>
                  <tbody>
                    {shown.map((c) => (
                      <tr key={c.id}>
                        <td><strong>{c.name}</strong></td>
                        <td className="nowrap"><CapabilityBadge status={c.status} phase={c.phase} /></td>
                        <td className="detail">{c.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
        </Card>
        <Card title={<><Cpu size={17} /> Hardware</>}>
          {!hw ? <LoadingRows rows={5} height={20} /> : (
            <div className="hw">
              <div className="hw-row"><span>System</span><span>{hw.os}</span></div>
              <div className="hw-row"><span>CPU threads</span><span>{hw.cpu_threads ?? 'unknown'}</span></div>
              <div className="hw-row"><span>Memory</span><span>{hw.ram_gb != null ? `${hw.ram_gb} GB` : 'unknown'}</span></div>
              <div className="hw-row"><span>GPU (CUDA)</span><span>{hw.gpu ?? 'not detected'}</span></div>
              <div className="hw-row"><span>Free disk</span><span>{hw.disk_free_gb != null ? `${hw.disk_free_gb} GB` : 'unknown'}</span></div>
              <p className="small muted">GPU detection needs PyTorch. "Not detected" can mean PyTorch is not installed.</p>
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
