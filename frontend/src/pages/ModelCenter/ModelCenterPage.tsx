import { Cpu, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { ErrorState, LoadingRows, UnavailableNotice } from '../../components/states'
import { Button, Card, CapabilityBadge, PageHeading, Tabs } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'

type Cat = 'all' | 'engine' | 'image' | 'video' | 'generation' | 'analysis' | 'runtime'

export default function ModelCenterPage() {
  const [refresh, setRefresh] = useState(0)
  const [cat, setCat] = useState<Cat>('all')
  const report = useAsync(() => api.capabilities(refresh > 0), [refresh])
  const caps = report.data?.capabilities ?? []
  const shown = cat === 'all' ? caps : caps.filter((c) => c.category === cat)
  const hw = report.data?.hardware

  return (
    <div className="page">
      <PageHeading title="AI Model Center" subtitle="What is really installed and working on this computer."
        actions={<Button onClick={() => setRefresh((r) => r + 1)} disabled={report.loading}><RefreshCw size={15} /> Re-check</Button>} />
      <UnavailableNotice tone="info" title="Install, update and remove buttons are not available yet">
        AI Kinz cannot download or manage models yet, so this page only reports status. Optional models are
        listed in <code>requirements-ai.txt</code>.
      </UnavailableNotice>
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
