import { FolderOpen, Plus, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ConfirmDialog } from '../../components/Dialog'
import { NewProjectDialog, ProjectCard, RenameProjectDialog } from '../../components/projects'
import { EmptyState, ErrorState, LoadingGrid } from '../../components/states'
import { Button, PageHeading, Tabs } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import type { Project, ProjectKind } from '../../types/api'

type Filter = 'all' | ProjectKind

export default function ProjectsPage() {
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const [debounced, setDebounced] = useState(q)
  const [filter, setFilter] = useState<Filter>('all')
  const [showNew, setShowNew] = useState(false)
  const [renaming, setRenaming] = useState<Project | null>(null)
  const [deleting, setDeleting] = useState<Project | null>(null)

  // Follow ?q= from the top-bar search (adjust state during render, not in an effect).
  const urlQ = params.get('q') ?? ''
  const [lastUrlQ, setLastUrlQ] = useState(urlQ)
  if (urlQ !== lastUrlQ) {
    setLastUrlQ(urlQ)
    setQ(urlQ)
  }
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 250)
    return () => clearTimeout(t)
  }, [q])

  const list = useAsync(() => api.projects(debounced, filter === 'all' ? '' : filter), [debounced, filter])
  const projects = list.data?.projects ?? []

  return (
    <div className="page">
      <PageHeading title="My Projects" subtitle="Find, reopen and organise your work. Originals are never overwritten."
        actions={<Button variant="primary" onClick={() => setShowNew(true)}><Plus size={16} /> New project</Button>} />

      <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
        <label className="search" style={{ flex: '0 1 360px' }}>
          <Search size={16} />
          <input aria-label="Search projects" placeholder="Search by name…" value={q}
            onChange={(e) => { setQ(e.target.value); setParams(e.target.value ? { q: e.target.value } : {}, { replace: true }) }} />
        </label>
        <Tabs label="Filter projects" value={filter} onChange={setFilter} tabs={[
          { id: 'all', label: 'All' }, { id: 'image', label: 'Images' }, { id: 'video', label: 'Videos' },
          { id: 'generation', label: 'Generated' }, { id: 'mixed', label: 'Mixed' },
        ]} />
      </div>

      {list.loading ? <LoadingGrid count={8} />
        : list.error ? <ErrorState message={list.error} onRetry={list.reload} />
        : projects.length === 0 ? (
          <EmptyState icon={<FolderOpen size={22} />} title={debounced || filter !== 'all' ? 'No matching projects' : 'No projects yet'}
            action={<Button variant="primary" size="sm" onClick={() => setShowNew(true)}><Plus size={14} /> New project</Button>}>
            {debounced || filter !== 'all' ? 'Try a different search or filter.' : 'Create a project, then upload images or videos into it.'}
          </EmptyState>
        ) : (
          <div className="grid-cards">
            {projects.map((p) => (
              <ProjectCard key={p.id} project={p} onRename={() => setRenaming(p)} onDelete={() => setDeleting(p)} />
            ))}
          </div>
        )}

      {showNew && <NewProjectDialog onClose={() => setShowNew(false)} />}
      {renaming && (
        <RenameProjectDialog project={renaming} onClose={() => setRenaming(null)}
          onRenamed={(np) => list.setData((d) => d && { projects: d.projects.map((x) => (x.id === np.id ? { ...x, ...np } : x)) })} />
      )}
      {deleting && (
        <ConfirmDialog title="Delete project?" danger confirmLabel="Delete project"
          message={<>“{deleting.name}” will be removed from your project list. The original files stay on this computer.</>}
          onClose={() => setDeleting(null)}
          onConfirm={async () => {
            await api.deleteProject(deleting.id)
            list.setData((d) => d && { projects: d.projects.filter((x) => x.id !== deleting.id) })
          }} />
      )}
    </div>
  )
}
