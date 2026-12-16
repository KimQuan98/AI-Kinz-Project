import { Check, Columns2, Download, Eye, GitCompareArrows, Image as ImageIcon, Maximize2, RefreshCw, RotateCcw, Sparkles, SquareSplitHorizontal, Wand2, X, ZoomIn } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { EmptyState, ErrorState, LoadingRows } from '../../components/states'
import { StudioWorkspace } from '../../components/StudioWorkspace'
import { Button, Tabs } from '../../components/ui'
import { formatBytes } from '../../lib/format'
import { AnalysisPanel } from '../../features/image/AnalysisPanel'
import { CompareView, type CompareMode } from '../../features/image/CompareView'
import { EditJobs } from '../../features/image/EditJobs'
import { GenerativePanel } from '../../features/image/GenerativePanel'
import { OperationList } from '../../features/image/OperationList'
import { PlanEditor } from '../../features/image/PlanEditor'
import { RemovedVersions } from '../../features/image/RemovedVersions'
import { stepFor } from '../../features/image/planSteps'
import { useAnalysis } from '../../features/image/useAnalysis'
import { usePreview } from '../../features/image/usePreview'
import { useVersions } from '../../features/image/useVersions'
import { VersionPanel } from '../../features/image/VersionPanel'
import { VersionStrip } from '../../features/image/VersionStrip'
import { shortName, versionNumbers } from '../../features/image/versionNumbers'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import '../../styles/image-studio.css'
import type { EditPlan, Media, Operation, PlanStep } from '../../types/api'

type Tab = 'analyze' | 'auto' | 'manual' | 'generative'

export default function ImageStudioPage() {
  const [tab, setTab] = useState<Tab>('analyze')
  const [actual, setActual] = useState(false)
  const ops = useAsync(() => api.imageOperations(), [])

  // The original picked in the rail, and the image being viewed/edited
  // (the original or one of its versions).
  const [original, setOriginal] = useState<Media | null>(null)
  const [projectMedia, setProjectMedia] = useState<Media[]>([])
  const [viewId, setViewId] = useState<string | null>(null)
  const versions = useVersions(original?.id ?? null, (v) => setViewId(v.media.id))
  const viewing: Media | null = original
    ? (versions.versions.find((v) => v.media.id === viewId)?.media ?? original) : null
  const viewingVersion = versions.versions.find((v) => v.media.id === viewing?.id) ?? null
  // One numbering for the strip, the display, the comparison, the removed list and the announcement (S7-F3 review).
  const numbers = useMemo(() => versionNumbers(versions.versions, versions.removed), [versions.versions, versions.removed])
  const versionNo = viewingVersion ? numbers.get(viewingVersion.id) ?? 0 : 0
  // M8 S7-F3: after a restore by keyboard the Restore button is gone; the focus goes to the restored version.
  const focusAfterRestore = useRef<string | null>(null)
  useEffect(() => {
    const id = focusAfterRestore.current
    if (!id || !versions.versions.some((v) => v.media.id === id)) return
    focusAfterRestore.current = null
    document.querySelector<HTMLElement>('.versions [role=option][aria-selected=true]')?.focus()
  }, [versions.versions])
  const analysis = useAnalysis(viewing?.id ?? null)

  // One working plan per viewed image.
  const [plans, setPlans] = useState<Record<string, EditPlan>>({})
  const [planBusy, setPlanBusy] = useState(false)
  const [planError, setPlanError] = useState<string | null>(null)
  const [applying, setApplying] = useState(false)
  const plan = viewing ? plans[viewing.id] ?? null : null
  const setPlan = (p: EditPlan | null) => {
    if (!viewing) return
    const id = viewing.id
    setPlans((all) => {
      const next = { ...all }
      if (p) next[id] = p
      else delete next[id]
      return next
    })
  }

  async function recommend() {
    if (!viewing) return
    setPlanBusy(true)
    setPlanError(null)
    try {
      const r = await api.recommendPlan(viewing.id)
      setPlan(r.plan)
      if (!analysis.analysis) void analysis.run()   // cached on the server now; sync the Analyze tab
      setTab('auto')
    } catch (e) {
      setPlanError(e instanceof Error ? e.message : String(e))
    } finally {
      setPlanBusy(false)
    }
  }

  async function apply() {
    if (!viewing || !plan) return
    setApplying(true)
    setPlanError(null)
    try {
      const { job } = await api.applyEdits(viewing.id, plan)
      versions.track(job)
    } catch (e) {
      setPlanError(e instanceof Error ? e.message : String(e))
    } finally {
      setApplying(false)
    }
  }

  const preview = usePreview(viewing?.id ?? null, plan, ops.data?.operations ?? [])
  // Stage: a single image, or a before/after comparison (live preview, or a version vs the original).
  const [compareMode, setCompareMode] = useState<CompareMode>('slider')
  const [compareOriginal, setCompareOriginal] = useState(false)
  const comparing = preview.url
    ? { before: viewing?.url ?? '', after: preview.url, beforeLabel: 'Before', afterLabel: preview.stale ? 'Preview (updating…)' : 'Preview' }
    : compareOriginal && viewingVersion && original
      ? { before: original.url, after: viewingVersion.media.url, beforeLabel: 'Original', afterLabel: `Version ${versionNo}` }
      : null

  function addStep(op: Operation | PlanStep) {
    const base: EditPlan = plan ?? { version: 1, steps: [], notes: [] }
    const step = 'op' in op ? op : stepFor(op)
    setPlan({ ...base, steps: [...base.steps, step] })
    setTab('auto')
  }

  const opList = ops.data?.operations ?? []
  const bgChoices = projectMedia.filter((m) => m.media_type === 'image' && m.role === 'original' && m.id !== original?.id)
  const enabledCount = plan?.steps.filter((s) => s.enabled).length ?? 0
  const viewName = viewingVersion ? `Version ${versionNo}${viewingVersion.label ? ` · ${viewingVersion.label}` : ''}` : 'Original'

  return (
    <StudioWorkspace
      kind="image" mediaTypes={['image']} railFilter={(m) => m.role === 'original'}
      onSelectionChange={({ selected, projectMedia: pm }) => {
        setOriginal(selected)
        setProjectMedia(pm)
        setViewId(selected?.id ?? null)
        setCompareOriginal(false)
      }}
      accept=".jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.gif,image/*" formats="JPG · PNG · WEBP · BMP · TIFF · GIF"
      renderStage={({ project }) => (
        <>
          <div className="stage-bar">
            <div>
              <h2 style={{ fontSize: 17 }}>Image Studio</h2>
              <span className="small muted">{project ? project.name : 'No project selected'}{viewing ? ` · ${viewName}` : ''}</span>
            </div>
            {viewing && (
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                {comparing && (
                  <span className="stage-modes" role="group" aria-label="Comparison layout">
                    <button type="button" className="btn sm" aria-pressed={compareMode === 'slider'} onClick={() => setCompareMode('slider')}><SquareSplitHorizontal size={14} /> Slider</button>
                    <button type="button" className="btn sm" aria-pressed={compareMode === 'side'} onClick={() => setCompareMode('side')}><Columns2 size={14} /> Side by side</button>
                  </span>
                )}
                {preview.url && <button type="button" className="btn sm" onClick={preview.clear}><X size={14} /> Close preview</button>}
                {!preview.url && viewingVersion && (
                  <button type="button" className="btn sm" aria-pressed={compareOriginal} onClick={() => setCompareOriginal((c) => !c)}>
                    <GitCompareArrows size={14} /> Compare with original
                  </button>
                )}
                <button type="button" className="btn sm" aria-pressed={!actual} onClick={() => setActual(false)}><Maximize2 size={14} /> Fit</button>
                <button type="button" className="btn sm" aria-pressed={actual} onClick={() => setActual(true)}><ZoomIn size={14} /> 100%</button>
                <a className="btn sm" href={`${viewing.url}?download=1`}><Download size={14} /> Download</a>
              </div>
            )}
          </div>
          <div className={`stage-canvas ${actual ? 'actual' : ''}`}>
            {viewing && comparing ? <CompareView {...comparing} mode={compareMode} busy={preview.busy} />
              : viewing ? <img src={viewing.url} alt={viewName} />
              : <EmptyState icon={<ImageIcon size={22} />} title="No image selected">
                  Upload an image on the left. It is stored as an untouched original inside the project.
                </EmptyState>}
          </div>
        </>
      )}
      renderFoot={(w) => (
        <div className="stage-foot">
          {original && viewing ? (
            <div className="versions-row">
              <VersionStrip original={original} versions={versions.versions} numbers={numbers} jobs={versions.jobs}
                viewId={viewing.id} onView={setViewId} />
              <span className="small muted versions-hint">
                Every edit is saved as a new version. The original is never changed.
              </span>
            </div>
          ) : <span className="small muted">Versions appear here after you apply an edit.</span>}
          {original && viewing && (
            <RemovedVersions numbers={numbers} removed={versions.removed} onFailed={versions.reload}
              onRestored={(v) => {
                focusAfterRestore.current = v.media.id
                setViewId(v.media.id); versions.reload()
                w.notify?.(`Restored “${shortName(numbers.get(v.id), v.label)}”.`)
              }} />
          )}
          {versions.error && <div className="form-error">{versions.error}</div>}
        </div>
      )}
      renderAssistant={() => (
        <>
          <div className="assist-head">
            <h3><Sparkles size={17} color="var(--primary)" /> AI Assistant</h3>
            <Tabs label="Assistant" value={tab} onChange={setTab} tabs={[
              { id: 'analyze', label: 'Analyze' }, { id: 'auto', label: 'Auto Edit', count: enabledCount || undefined },
              { id: 'manual', label: 'Manual' }, { id: 'generative', label: 'Generative' },
            ]} />
          </div>
          <div className="assist-body">
            {!viewing && <p className="small muted">Select or upload an image to start.</p>}
            {viewing && viewingVersion && (
              <p className="small muted editing-of">Working on {viewName}. New edits are saved as a further version.</p>
            )}

            {viewing && tab === 'analyze' && <AnalysisPanel state={analysis} onPlan={() => void recommend()} />}

            {viewing && tab === 'auto' && (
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
                        <span className="small muted">{enabledCount} of {plan.steps.length} steps on</span>
                      </div>
                      <Button size="sm" variant="ghost" onClick={() => void recommend()} title="Rebuild the recommended plan">
                        <RotateCcw size={14} /> Reset
                      </Button>
                    </div>
                    {plan.notes.map((n) => <div key={n} className="plan-note">{n}</div>)}
                    {plan.steps.length > 0
                      ? <PlanEditor plan={plan} ops={opList} images={bgChoices} onChange={setPlan} disabled={applying} />
                      : <p className="small muted">No steps. Add edits from the Manual tab.</p>}
                    <div className="apply-bar">
                      {(preview.busy || preview.error || (preview.stale && !preview.busy)) && (
                        <div className="preview-status" role="status">
                          {preview.busy ? 'Rendering preview…'
                            : preview.error ? <span className="form-error">{preview.error}</span>
                            : 'The plan changed since this preview.'}
                        </div>
                      )}
                      <div className="apply-row">
                        <Button disabled={plan.steps.length === 0 || preview.busy} onClick={preview.render}>
                          {preview.url ? <RefreshCw size={15} /> : <Eye size={15} />} {preview.url ? 'Update preview' : 'Preview'}
                        </Button>
                        <Button variant="primary" disabled={enabledCount === 0 || applying} onClick={() => void apply()}>
                          <Check size={15} /> {applying ? 'Starting…' : `Apply ${enabledCount} step${enabledCount === 1 ? '' : 's'}`}
                        </Button>
                      </div>
                      <span className="small muted">
                        Preview is a reduced-size render and is not saved. Apply creates a full-resolution version in the background.
                      </span>
                    </div>
                    {planError && <div className="form-error" role="alert">{planError}</div>}
                  </>
                )
            )}

            {viewing && tab === 'manual' && (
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

            {viewing && tab === 'generative' && <GenerativePanel ops={opList} images={bgChoices} onAdd={addStep} />}

            {viewing && (
              <>
                <EditJobs jobs={versions.jobs} onChanged={versions.reload} onTrack={versions.track} />
                <VersionPanel viewing={viewing} version={viewingVersion} versionNo={versionNo} exports={versions.exports}
                  opLabel={(id) => opList.find((o) => o.id === id)?.label ?? id}
                  onChanged={versions.reload} onTrack={versions.track}
                  onRemoved={() => { setViewId(original?.id ?? null); setCompareOriginal(false) }} />
              </>
            )}

            {viewing && (
              <dl className="meta-list" aria-label="Image details">
                <dt>Showing</dt><dd>{viewName}</dd>
                <dt>File</dt><dd>{viewing.filename ?? `${original?.filename ?? 'image'} (edited copy)`}</dd>
                <dt>Size</dt><dd>{viewing.width} × {viewing.height} px</dd>
                <dt>Type</dt><dd>{viewing.mime}</dd>
                <dt>File size</dt><dd>{formatBytes(viewing.size_bytes)}</dd>
              </dl>
            )}
          </div>
        </>
      )}
    />
  )
}
