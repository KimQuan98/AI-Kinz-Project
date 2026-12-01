import { Clapperboard, Image as ImageIcon, Layers, Pencil, Sparkles, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import type { Project, ProjectKind } from '../types/api'
import { FormDialog } from './Dialog'
import { Button, timeAgo } from './ui'

export const KIND_LABEL: Record<ProjectKind, string> = {
  image: 'Image project', video: 'Video project', generation: 'AI generation', mixed: 'Mixed media',
}

export function KindIcon({ kind, size = 22 }: { kind: ProjectKind; size?: number }) {
  if (kind === 'image') return <ImageIcon size={size} />
  if (kind === 'video') return <Clapperboard size={size} />
  if (kind === 'generation') return <Sparkles size={size} />
  return <Layers size={size} />
}

/** Which studio a project opens in. */
export function studioPath(p: Project): string {
  const base = p.kind === 'video' ? '/video' : p.kind === 'generation' ? '/generate' : '/image'
  return `${base}?project=${p.id}`
}

export function ProjectCard({ project, onRename, onDelete }:
  { project: Project; onRename?: () => void; onDelete?: () => void }) {
  return (
    <article className="pcard">
      <Link to={studioPath(project)} className="pcard-cover" aria-label={`Open ${project.name}`}>
        {project.cover_url ? <img src={project.cover_url} alt="" loading="lazy" /> : <KindIcon kind={project.kind} size={30} />}
      </Link>
      <div className="pcard-body">
        <Link to={studioPath(project)} className="pcard-name" title={project.name}>{project.name}</Link>
        <div className="pcard-meta">
          <span>{KIND_LABEL[project.kind]} · {project.media_count ?? 0} file{project.media_count === 1 ? '' : 's'}</span>
          {(onRename || onDelete) && (
            <span className="pcard-actions">
              {onRename && <Button variant="ghost" size="sm" icon aria-label={`Rename ${project.name}`} onClick={onRename}><Pencil size={14} /></Button>}
              {onDelete && <Button variant="ghost" size="sm" icon aria-label={`Delete ${project.name}`} onClick={onDelete}><Trash2 size={14} /></Button>}
            </span>
          )}
        </div>
        <span className="small muted">Edited {timeAgo(project.updated_at)}</span>
      </div>
    </article>
  )
}

export function NewProjectDialog({ onClose, defaultKind = 'image', openAfter = true, onCreated }: {
  onClose: () => void; defaultKind?: ProjectKind; openAfter?: boolean; onCreated?: (p: Project) => void
}) {
  const [name, setName] = useState('')
  const [kind, setKind] = useState<ProjectKind>(defaultKind)
  const navigate = useNavigate()
  return (
    <FormDialog title="New project" submitLabel="Create project" onClose={onClose} canSubmit={name.trim().length > 0}
      onSubmit={async () => {
        const { project } = await api.createProject(name.trim(), kind)
        onCreated?.(project)
        if (openAfter) navigate(studioPath(project))
      }}>
      <div className="field">
        <label htmlFor="np-name">Name</label>
        <input id="np-name" className="input" value={name} maxLength={200} onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Summer product shoot" />
      </div>
      <div className="field">
        <label htmlFor="np-kind">Type</label>
        <select id="np-kind" className="select" value={kind} onChange={(e) => setKind(e.target.value as ProjectKind)}>
          <option value="image">Image project</option>
          <option value="video">Video project</option>
          <option value="generation">AI generation</option>
          <option value="mixed">Mixed media</option>
        </select>
      </div>
    </FormDialog>
  )
}

export function RenameProjectDialog({ project, onClose, onRenamed }:
  { project: Project; onClose: () => void; onRenamed: (p: Project) => void }) {
  const [name, setName] = useState(project.name)
  return (
    <FormDialog title="Rename project" submitLabel="Save" onClose={onClose} canSubmit={name.trim().length > 0}
      onSubmit={async () => onRenamed((await api.renameProject(project.id, name.trim())).project)}>
      <div className="field">
        <label htmlFor="rp-name">Name</label>
        <input id="rp-name" className="input" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
      </div>
    </FormDialog>
  )
}
