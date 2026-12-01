import { Download, Image as ImageIcon, Maximize2, Plus, RotateCcw, Sparkles, Wand2, ZoomIn } from 'lucide-react'
import { useState } from 'react'
import { EmptyState, ErrorState, LoadingRows, UnavailableNotice } from '../../components/states'
import { StudioWorkspace } from '../../components/StudioWorkspace'
import { Button, Tabs, formatBytes } from '../../components/ui'
import { AnalysisPanel } from '../../features/image/AnalysisPanel'
import { OperationList } from '../../features/image/OperationList'
import { PlanEditor, stepFor } from '../../features/image/PlanEditor'
import { useAnalysis } from '../../features/image/useAnalysis'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import '../../styles/image-studio.css'
import type { EditPlan, Media, Operation } from '../../types/api'

type Tab = 'analyze' | 'auto' | 'manual' | 'generative'

export default function ImageStudioPage() {
  const [tab, setTab] = useState<Tab>('analyze')
  const [actual, setActual] = useState(false)
  const ops = useAsync(() => api.imageOperations(), [])
  const [current, setCurrent] = useState<Media | null>(null)
  const [projectMedia, setProjectMedia] = useState<Media[]>([])
  const analysis = useAnalysis(current?.id ?? null)

  // One working plan per image, kept while you move between images.
  const [plans, setPlans] = useState<Record<string, EditPlan>>({})
  const [planBusy, setPlanBusy] = useState(false)
  const [planError, setPlanError] = useState<string | null>(null)
  const plan = current ? plans[current.id] ?? null : null
  const setPlan = (p: EditPlan | null) => {
    if (!current) return
    setPlans((all) => {
      const next = { ...all }
      if (p) next[current.id] = p
      else delete next[current.id]
      return next
    })
  }

  async function recommend() {
    if (!current) return
    setPlanBusy(true)
    setPlanError(null)
    try {
      const r = await api.recommendPlan(current.id)
      setPlan(r.plan)
      if (!analysis.analysis) void analysis.run()   // cached on the server now; sync the Analyze tab
      setTab('auto')
    } catch (e) {
      setPlanError(e instanceof Error ? e.message : String(e))
    } finally {
      setPlanBusy(false)
    }
  }

  function addStep(op: Operation) {
    const base: EditPlan = plan ?? { version: 1, steps: [], notes: [] }
    setPlan({ ...base, steps: [...base.steps, stepFor(op)] })
    setTab('auto')
  }

  const opList = ops.data?.operations ?? []
  const bgChoices = projectMedia.filter((m) => m.media_type === 'image' && m.id !== current?.id)
  const enabledCount = plan?.steps.filter((s) => s.enabled).length ?? 0

  return (
    <StudioWorkspace
      kind="image" mediaTypes={['image']} railFilter={(m) => m.role === 'original'}
      onSelectionChange={({ selected, projectMedia: pm }) => { setCurrent(selected); setProjectMedia(pm) }}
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
              { id: 'analyze', label: 'Analyze' }, { id: 'auto', label: 'Auto Edit', count: enabledCount || undefined },
              { id: 'manual', label: 'Manual' }, { id: 'generative', label: 'Generative' },
            ]} />
          </div>
          <div className="assist-body">
            {!selected && <p className="small muted">Select or upload an image to start.</p>}

            {selected && tab === 'analyze' && <AnalysisPanel state={analysis} onPlan={() => void recommend()} />}

            {selected && tab === 'auto' && (
              planBusy ? <LoadingRows rows={3} height={70} />
                : !plan ? (
                  <div className="state" style={{ padding: '18px 8px' }}>
                    <div className="state-icon"><Wand2 size={22} /></div>
                    <h3>Build an edit plan</h3>
                    <p>AI Kinz measures the image, then proposes corrections with the reason for each one. You review
                      and adjust everything before it is applied.</p>
                    <Button variant="primary" onClick={() => void recommend()}><Wand2 size={15} /> Build plan</Button>
                    {planError && <div className="form-error" role="alert">{planError}</div>}
                  </div>
                ) : (
                  <>
                    <div className="analysis-head">
                      <div>
                        <strong>Edit plan</strong>
                        <span className="small muted">{enabledCount} of {plan.steps.length} steps on · generated from the analysis</span>
                      </div>
                      <Button size="sm" variant="ghost" onClick={() => void recommend()} title="Rebuild the recommended plan">
                        <RotateCcw size={14} /> Reset
                      </Button>
                    </div>
                    {plan.notes.map((n) => <div key={n} className="plan-note">{n}</div>)}
                    {plan.steps.length > 0
                      ? <PlanEditor plan={plan} ops={opList} images={bgChoices} onChange={setPlan} />
                      : <p className="small muted">No steps. Add edits from the Manual tab.</p>}
                    {planError && <div className="form-error" role="alert">{planError}</div>}
                    <p className="small muted">Preview and apply are being built next in Phase 2.</p>
                  </>
                )
            )}

            {selected && tab === 'manual' && (
              ops.loading ? <LoadingRows rows={4} height={56} />
                : ops.error ? <ErrorState message={ops.error} onRetry={ops.reload} />
                : (
                  <>
                    <p className="small muted">
                      Add any edit to the plan. These are the only edits AI Kinz can make; unavailable ones show what is
                      missing on this computer.
                    </p>
                    <OperationList ops={opList} onAdd={addStep} />
                  </>
                )
            )}

            {selected && tab === 'generative' && (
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
