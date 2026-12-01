import { Download, Image as ImageIcon, Maximize2, Plus, Sparkles, ZoomIn } from 'lucide-react'
import { useState } from 'react'
import { EmptyState, ErrorState, LoadingRows, UnavailableNotice } from '../../components/states'
import { StudioWorkspace } from '../../components/StudioWorkspace'
import { Tabs, formatBytes } from '../../components/ui'
import { AnalysisPanel } from '../../features/image/AnalysisPanel'
import { OperationList } from '../../features/image/OperationList'
import { useAnalysis } from '../../features/image/useAnalysis'
import type { Media } from '../../types/api'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import '../../styles/image-studio.css'

type Tab = 'analyze' | 'auto' | 'manual' | 'generative'

export default function ImageStudioPage() {
  const [tab, setTab] = useState<Tab>('analyze')
  const [actual, setActual] = useState(false)
  const ops = useAsync(() => api.imageOperations(), [])
  const [current, setCurrent] = useState<Media | null>(null)
  const analysis = useAnalysis(current?.id ?? null)

  return (
    <StudioWorkspace
      kind="image" mediaTypes={['image']} railFilter={(m) => m.role === 'original'}
      onSelectionChange={({ selected }) => setCurrent(selected)}
      accept=".jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.gif,image/*" formats="JPG · PNG · WEBP · BMP · TIFF · GIF"
      renderStage={({ selected, project }) => (
        <>
          <div className="stage-bar">
            <div>
              <h2 style={{ fontSize: 17 }}>Image Studio</h2>
              <span className="small muted">{project ? project.name : 'No project selected'}</span>
            </div>
            {selected && (
              <div style={{ display: 'flex', gap: 6 }}>
                <button type="button" className="btn sm" aria-pressed={!actual} onClick={() => setActual(false)}><Maximize2 size={14} /> Fit</button>
                <button type="button" className="btn sm" aria-pressed={actual} onClick={() => setActual(true)}><ZoomIn size={14} /> 100%</button>
                <a className="btn sm" href={`${selected.url}?download=1`}><Download size={14} /> Original</a>
              </div>
            )}
          </div>
          <div className={`stage-canvas ${actual ? 'actual' : ''}`}>
            {selected ? <img src={selected.url} alt={selected.filename ?? 'Selected image'} />
              : <EmptyState icon={<ImageIcon size={22} />} title="No image selected">
                  Upload an image on the left. It is stored as an untouched original inside the project.
                </EmptyState>}
          </div>
        </>
      )}
      renderFoot={({ selected }) => (
        <div className="stage-foot">
          <div className="versions" aria-label="Versions">
            {selected && (
              <div className="version-chip"><div className="vthumb"><img src={selected.url} alt="" /></div>Original</div>
            )}
            <div className="version-chip placeholder" title="Edited versions are being built in Phase 2">
              <div className="vthumb"><Plus size={16} /></div>Versions
            </div>
            <span className="small muted" style={{ marginLeft: 'auto' }}>
              Edits will be saved as new versions. The original is never overwritten.
            </span>
          </div>
        </div>
      )}
      renderAssistant={({ selected }) => (
        <>
          <div className="assist-head">
            <h3><Sparkles size={17} color="var(--primary)" /> AI Assistant</h3>
            <Tabs label="Assistant" value={tab} onChange={setTab} tabs={[
              { id: 'analyze', label: 'Analyze' }, { id: 'auto', label: 'Auto Edit' },
              { id: 'manual', label: 'Manual' }, { id: 'generative', label: 'Generative' },
            ]} />
          </div>
          <div className="assist-body">
            {tab === 'analyze' && (selected
              ? <AnalysisPanel state={analysis} />
              : <p className="small muted">Select or upload an image to analyse it.</p>)}
            {tab === 'auto' && (
              <UnavailableNotice title="Auto Edit is being built (Phase 2)">
                You will review an editable plan built from the analysis before anything is applied.
              </UnavailableNotice>
            )}
            {tab === 'manual' && (
              ops.loading ? <LoadingRows rows={4} height={56} />
                : ops.error ? <ErrorState message={ops.error} onRetry={ops.reload} />
                : (
                  <>
                    <p className="small muted">
                      These are the only edits AI Kinz can make. Unavailable ones show what is missing on this computer.
                    </p>
                    <OperationList ops={ops.data?.operations ?? []} />
                  </>
                )
            )}
            {tab === 'generative' && (
              <UnavailableNotice title="Not implemented">
                Object removal, text removal and generative fill need an inpainting model, which AI Kinz does not
                have yet. They will stay unavailable until a real model is added.
              </UnavailableNotice>
            )}
            {selected && (
              <dl className="meta-list" aria-label="Image details">
                <dt>File</dt><dd>{selected.filename}</dd>
                <dt>Size</dt><dd>{selected.width} × {selected.height} px</dd>
                <dt>Type</dt><dd>{selected.mime}</dd>
                <dt>File size</dt><dd>{formatBytes(selected.size_bytes)}</dd>
              </dl>
            )}
          </div>
        </>
      )}
    />
  )
}
