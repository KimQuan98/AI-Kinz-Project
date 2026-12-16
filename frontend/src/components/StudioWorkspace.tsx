import { FolderPlus, Trash2, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useAsync } from '../hooks/useAsync'
import { ApiError, api } from '../services/api'
import type { Media, MediaType, Project, ProjectKind } from '../types/api'
import { DeleteMediaDialog, DeleteProjectDialog, RemovedFiles } from './DeleteDialogs'
import { NewProjectDialog } from './projects'
import { EmptyState, ErrorState, LoadingRows } from './states'
import { Button } from './ui'
import { formatDuration } from '../lib/format'
import { UploadDropzone } from './UploadDropzone'
import { UploadProgress, type UploadState } from './UploadProgress'

export interface WorkspaceRender {
  project: Project | null
  selected: Media | null
  /** Every live media item in the project (including versions). */
  projectMedia: Media[]
  /** Reload the project's media (e.g. after a job added a file: M6 S3 Extract audio). */
  reloadMedia?: () => void
  /** Media removed from the project in this view and not restored since: a sequence that
   *  uses one shows its clips as missing at once, without a reload (S8-F2). */
  removedMedia?: ReadonlySet<string>
  /** Show a note in the rail and say it in the rail's polite live region (M8 S7-F3: a restored version). */
  notify?: (note: string) => void
}

/**
 * Three-zone editing layout shared by Image Studio and Video Studio:
 * media rail (real project + upload + selection) | stage | assistant panel.
 */
/** M8 S6 (K10): what to do after a refused upload, by the kind of refusal (the server's message gives the cause). */
function uploadNextStep(e: unknown): string {
  const status = e instanceof ApiError ? e.status : -1
  if (status === 400 || status === 415 || status === 422)
    return ' Choose another file, or convert it to a common format (MP4, MOV, MP3, WAV, PNG or JPG) and upload it again.'
  if (status === 413) return ' Choose a smaller file, or shorten it, and upload it again.'
  if (status === 0) return ' Check that the AI Kinz server is running, then try again.'
  return ' Try again.'
}

export function StudioWorkspace({ kind, mediaTypes, railFilter, onSelectionChange, accept, formats, renderStage, renderFoot, renderAssistant, renderRailTop, renderBottom, renderThumb, renderThumbBadge, draggableMedia }: {
  kind: Extract<ProjectKind, 'image' | 'video'>
  mediaTypes: MediaType[]
  /** Which media the rail lists (e.g. only originals; versions are shown elsewhere). */
  railFilter?: (m: Media) => boolean
  /** Called when the selected media (or project) changes. */
  onSelectionChange?: (w: WorkspaceRender) => void
  accept: string
  formats: string
  renderStage: (w: WorkspaceRender) => ReactNode
  renderFoot: (w: WorkspaceRender) => ReactNode
  renderAssistant: (w: WorkspaceRender) => ReactNode
  /** Optional block under the project selector (Video Studio: sequences). */
  renderRailTop?: (w: WorkspaceRender) => ReactNode
  /** Optional full-width panel under the three zones (Video Studio: timeline). */
  renderBottom?: (w: WorkspaceRender) => ReactNode
  /** Optional thumbnail picture for a media item (null → the default). */
  renderThumb?: (m: Media) => ReactNode | null
  /** Optional badge on a thumbnail (Video Studio: preparing status). */
  renderThumbBadge?: (m: Media) => ReactNode
  /** Thumbnails can be dragged (Video Studio: onto the timeline). */
  draggableMedia?: boolean
}) {
  const [params, setParams] = useSearchParams()
  const projectId = params.get('project')
  const projects = useAsync(() => api.projects(), [])
  const detail = useAsync(async () => (projectId ? api.project(projectId) : null), [projectId])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [uploading, setUploading] = useState<UploadState | null>(null)
  const uploadAbort = useRef<AbortController | null>(null)
  const [uploadErrors, setUploadErrors] = useState<string[]>([])
  const [showNew, setShowNew] = useState(false)
  const [removing, setRemoving] = useState<Media | null>(null)
  const [deletingProject, setDeletingProject] = useState(false)
  const [removedKey, setRemovedKey] = useState(0)
  const [removedMedia, setRemovedMedia] = useState<ReadonlySet<string>>(() => new Set())
  const [note, setNote] = useState<string | null>(null)

  const usable = useMemo(
    () => (projects.data?.projects ?? []).filter((p) => p.kind === kind || p.kind === 'mixed'),
    [projects.data, kind])

  // pick the most recent suitable project when none is chosen
  useEffect(() => {
    if (!projectId && usable.length > 0) setParams({ project: usable[0]!.id }, { replace: true })
  }, [projectId, usable, setParams])

  const media = (detail.data?.media ?? []).filter(
    (m) => mediaTypes.includes(m.media_type) && (!railFilter || railFilter(m)))
  const selected = media.find((m) => m.id === selectedId) ?? media[0] ?? null
  const project = detail.data?.project ?? null

  async function upload(files: File[]) {
    if (!projectId) return
    setUploadErrors([])
    const ctl = new AbortController()
    uploadAbort.current = ctl
    for (const [i, f] of files.entries()) {
      if (ctl.signal.aborted) {
        setUploadErrors((errs) => [...errs, `${f.name}: not uploaded (cancelled)`])
        continue
      }
      const base: UploadState = { name: f.name, index: i + 1, count: files.length, loaded: 0, total: f.size,
        checking: false, startedAt: performance.now(), updatedAt: performance.now() }
      setUploading(base)
      try {
        const { media: m } = await api.uploadMedia(projectId, f,
          (p) => setUploading({ ...base, loaded: p.loaded, total: p.total || f.size, checking: p.done, updatedAt: performance.now() }), ctl.signal)
        detail.setData((d) => d && { ...d, media: [...d.media, m] })
        setSelectedId(m.id)
      } catch (e) {
        const next = ctl.signal.aborted ? '' : uploadNextStep(e)
        setUploadErrors((errs) => [...errs, `${f.name}: ${e instanceof Error ? e.message : String(e)}${next}`])
      }
    }
    uploadAbort.current = null
    setUploading(null)
    projects.reload()
  }

  const w: WorkspaceRender = { project, selected, projectMedia: detail.data?.media ?? [], reloadMedia: detail.reload, removedMedia,
    notify: setNote }
  const selKey = `${project?.id ?? ''}:${selected?.id ?? ''}:${w.projectMedia.map((m) => m.id).join(',')}`
  const notify = useRef(onSelectionChange)
  useEffect(() => { notify.current = onSelectionChange })
  const latest = useRef(w)
  useEffect(() => { latest.current = w })
  useEffect(() => { notify.current?.(latest.current) }, [selKey])

  return (
    <div className={`studio${renderBottom ? ' with-bottom' : ''}`}>
      <h1 className="sr-only">{kind === 'image' ? 'Image Studio' : 'Video Studio'}</h1>
      <aside className="rail" aria-label="Media">
        <div className="field">
          <label htmlFor="ws-project">Project</label>
          <div style={{ display: 'flex', gap: 6 }}>
            <select id="ws-project" className="select" value={projectId ?? ''}
              onChange={(e) => { setSelectedId(null); setParams(e.target.value ? { project: e.target.value } : {}) }}>
              {usable.length === 0 && <option value="">No {kind} projects</option>}
              {usable.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <Button icon aria-label="New project" title="New project" onClick={() => setShowNew(true)}><FolderPlus size={16} /></Button>
            {project && (
              <Button icon aria-label={`Delete project ${project.name}`} title="Delete this project"
                onClick={() => setDeletingProject(true)}><Trash2 size={16} /></Button>
            )}
          </div>
        </div>
        {/* M8 S6 (K8): a persistent live region, so the note is said when it appears (a region inserted together
            with its text is often not read); the visible note below is not a second region. */}
        <div className="sr-only" role="status" aria-live="polite" aria-atomic="true" data-testid="rail-note-live">{note ?? ''}</div>
        {note && (
          <div className="rail-note">
            <span>{note}</span>
            <button type="button" className="tl-tbtn" aria-label="Dismiss" onClick={() => setNote(null)}><X size={13} /></button>
          </div>
        )}

        {projects.loading || (projectId && detail.loading) ? <LoadingRows rows={3} height={70} />
          : projects.error ? <ErrorState message={projects.error} onRetry={projects.reload} />
          : !projectId ? (
            <EmptyState icon={<FolderPlus size={20} />} title={`Create a ${kind} project`}
              action={<Button variant="primary" size="sm" onClick={() => setShowNew(true)}>New project</Button>}>
              Your uploads are stored inside a project so originals, versions and exports stay together.
            </EmptyState>
          ) : detail.error ? <ErrorState message={detail.error} onRetry={detail.reload} />
          : (
            <>
              {renderRailTop?.(w)}
              <UploadDropzone accept={accept} formats={formats} onFiles={upload} disabled={!!uploading}
                busyLabel={uploading ? (uploading.count > 1 ? `Uploading ${uploading.index} of ${uploading.count}…` : 'Uploading…') : null} />
              {uploading && <UploadProgress state={uploading} onCancel={() => uploadAbort.current?.abort()} />}
              {uploadErrors.length > 0 && (
                <div className="form-error" role="alert">{uploadErrors.map((e) => <div key={e}>{e}</div>)}</div>
              )}
              {media.length === 0 ? (
                <p className="small muted">No {kind === 'image' ? 'images' : 'videos or audio'} in this project yet.</p>
              ) : (
                <div className="rail-list">
                  {media.map((m) => (
                    <div key={m.id} style={{ display: 'grid', gap: 4 }}>
                      <button type="button" className="thumb" aria-pressed={selected?.id === m.id}
                        onClick={() => setSelectedId(m.id)}
                        draggable={draggableMedia || undefined}
                        onDragStart={draggableMedia ? (e) => {
                          e.dataTransfer.setData('application/x-aikinz-media', m.id)
                          e.dataTransfer.setData('text/plain', m.filename ?? '')
                          e.dataTransfer.effectAllowed = 'copy'
                        } : undefined}
                        title={draggableMedia ? 'Drag onto the timeline' : undefined}>
                        {/* The name comes from the content, so it contains the visible duration and badges (WCAG 2.5.3). */}
                        <span className="sr-only">Select {m.filename ?? 'media'}</span>
                        {renderThumb?.(m) ?? (m.media_type === 'image' ? <img src={m.url} alt="" loading="lazy" />
                          : m.media_type === 'video' ? <video src={`${m.url}#t=0.5`} preload="metadata" muted />
                          : <span className="small">Audio</span>)}
                        {renderThumbBadge?.(m)}
                        {m.duration_s != null && <span className="thumb-tag">{formatDuration(m.duration_s)}</span>}
                      </button>
                      <span className="thumb-name" title={m.filename ?? ''}>{m.filename}</span>
                    </div>
                  ))}
                </div>
              )}
              {selected && (
                <Button size="sm" variant="ghost" onClick={() => setRemoving(selected)}
                  title="Remove from the project or delete the file permanently">
                  <Trash2 size={14} /> Delete selected…
                </Button>
              )}
              {projectId && (
                <RemovedFiles projectId={projectId} refreshKey={removedKey} onNote={setNote}
                  onRestored={(m) => {
                    detail.setData((d) => d && { ...d, media: [...d.media, m] }); setSelectedId(m.id); projects.reload()
                    setRemovedMedia((s) => { const n = new Set(s); n.delete(m.id); return n })
                  }} />
              )}
            </>
          )}
      </aside>

      <section className="stage" aria-label="Preview">
        {renderStage(w)}
        {renderFoot(w)}
      </section>

      <aside className="assist" aria-label="AI assistant">{renderAssistant(w)}</aside>

      {renderBottom && <div className="studio-bottom">{renderBottom(w)}</div>}

      {showNew && (
        <NewProjectDialog defaultKind={kind} openAfter={false} onClose={() => setShowNew(false)}
          onCreated={(p) => { projects.reload(); setParams({ project: p.id }) }} />
      )}
      {removing && (
        <DeleteMediaDialog media={removing} onClose={() => setRemoving(null)}
          onRemoved={() => {
            const id = removing.id
            detail.setData((d) => d && { ...d, media: d.media.filter((x) => x.id !== id) })
            setRemovedMedia((s) => new Set(s).add(id))
            setSelectedId(null); setRemovedKey((k) => k + 1); projects.reload()
            setNote(`Removed “${removing.filename}”. Its file is kept; restore it from “Removed files”.`)
          }}
          onPurged={(msg) => {
            // its versions went too: reload the whole project
            setSelectedId(null); detail.reload(); projects.reload(); setNote(msg)
          }} />
      )}
      {deletingProject && project && (
        <DeleteProjectDialog project={{ ...project, media_count: w.projectMedia.length }}
          onClose={() => setDeletingProject(false)}
          onDeleted={(msg) => {
            const gone = project.id
            projects.setData((d) => d && { projects: d.projects.filter((x) => x.id !== gone) })
            setSelectedId(null); setNote(msg); setParams({}, { replace: true })
          }} />
      )}
    </div>
  )
}
