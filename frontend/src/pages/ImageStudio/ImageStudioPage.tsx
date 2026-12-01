import { Download, Image as ImageIcon, Maximize2, Plus, Sparkles, ZoomIn } from 'lucide-react'
import { useState } from 'react'
import { UnavailableNotice } from '../../components/states'
import { StudioWorkspace } from '../../components/StudioWorkspace'
import { EmptyState } from '../../components/states'
import { Tabs, formatBytes } from '../../components/ui'

type Tab = 'analyze' | 'auto' | 'manual' | 'generative'

// Existing processors that Phase 2 will drive from the AI plan.
const EXISTING_OPS = [
  ['Auto white balance', 'Corrects colour cast'],
  ['Auto retouch', 'Skin smoothing and tone (needs PyTorch)'],
  ['Background removal', 'rembg / U2Net'],
  ['Face blur', 'Privacy protection'],
  ['Auto crop', 'Square, portrait or widescreen'],
  ['Upscale', 'Real-ESRGAN ×4 when installed'],
  ['Sharpen', 'AI sharpening (needs PyTorch)'],
  ['Text overlay', 'Captions and titles'],
] as const

export default function ImageStudioPage() {
  const [tab, setTab] = useState<Tab>('analyze')
  const [actual, setActual] = useState(false)

  return (
    <StudioWorkspace
      kind="image" mediaTypes={['image']}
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
            <div className="version-chip placeholder" title="Edited versions arrive in Phase 2">
              <div className="vthumb"><Plus size={16} /></div>Versions · Phase 2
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
            {tab === 'analyze' && (
              <UnavailableNotice title="Image analysis arrives in Phase 2">
                Exposure and clipping, colour cast, blur and resolution checks will appear here with confidence
                scores. Nothing is analysed yet, so no findings are shown.
              </UnavailableNotice>
            )}
            {tab === 'auto' && (
              <>
                <UnavailableNotice title="Auto Edit arrives in Phase 2">
                  You will review an editable plan built from these existing processors before anything is applied.
                </UnavailableNotice>
                {EXISTING_OPS.map(([n, d]) => (
                  <div key={n} className="op-row"><div><strong>{n}</strong><p>{d}</p></div><span className="badge">Phase 2</span></div>
                ))}
              </>
            )}
            {tab === 'manual' && (
              <UnavailableNotice title="Manual adjustments arrive in Phase 2">
                Until then, the original app's Edit tab can process images with these tools.
                <div style={{ marginTop: 8 }}><a href="/">Open the original app →</a></div>
              </UnavailableNotice>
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
