import { Copy, Film, Pencil, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ConfirmDialog, FormDialog } from '../../components/Dialog'
import { ErrorState, LoadingRows } from '../../components/states'
import { Button } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import type { SequenceSettings, SequenceSummary } from '../../types/video'

const FORMATS: { id: string; label: string; settings: Partial<SequenceSettings> }[] = [
  { id: '1080p30', label: 'Landscape 1920 × 1080 · 30 fps', settings: { width: 1920, height: 1080, fps: { num: 30, den: 1 } } },
  { id: '1080p2997', label: 'Landscape 1920 × 1080 · 29.97 fps', settings: { width: 1920, height: 1080, fps: { num: 30000, den: 1001 } } },
  { id: '1080p25', label: 'Landscape 1920 × 1080 · 25 fps', settings: { width: 1920, height: 1080, fps: { num: 25, den: 1 } } },
  { id: '1080p24', label: 'Film 1920 × 1080 · 24 fps', settings: { width: 1920, height: 1080, fps: { num: 24, den: 1 } } },
  { id: 'vertical', label: 'Vertical 1080 × 1920 · 30 fps (Shorts, Reels, TikTok)', settings: { width: 1080, height: 1920, fps: { num: 30, den: 1 } } },
  { id: 'square', label: 'Square 1080 × 1080 · 30 fps', settings: { width: 1080, height: 1080, fps: { num: 30, den: 1 } } },
  { id: '4k30', label: '4K 3840 × 2160 · 30 fps', settings: { width: 3840, height: 2160, fps: { num: 30, den: 1 } } },
]

/** Sequences (edits) of the current project, shown at the top of the media rail. */
export function SequenceList({ projectId, selectedId, onSelect, refreshKey, onDeleted }: {
  projectId: string
  selectedId: string | null
  onSelect: (id: string | null) => void
  refreshKey: number
  /** M8 S6 (K8): told the deleted sequence's name, to announce it. */
  onDeleted?: (name: string) => void
}) {
  const list = useAsync(() => api.sequences(projectId), [projectId, refreshKey])
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const [format, setFormat] = useState(FORMATS[0]!.id)
  const [renaming, setRenaming] = useState<SequenceSummary | null>(null)
  const [deleting, setDeleting] = useState<SequenceSummary | null>(null)
  const seqs = list.data?.sequences ?? []
  // Open the most recently edited sequence when none is chosen.
  const first = list.data?.sequences[0]?.id ?? null
  useEffect(() => { if (!selectedId && first) onSelect(first) }, [selectedId, first, onSelect])

  return (
    <div className="seq-list" aria-label="Sequences">
      <div className="seq-list-head">
        <span className="field-label">Sequences</span>
        <Button size="sm" onClick={() => { setName(`Sequence ${seqs.length + 1}`); setCreating(true) }}>
          <Plus size={14} /> New
        </Button>
      </div>
      {list.loading && !list.data ? <LoadingRows rows={2} height={34} />
        : list.error ? <ErrorState message={list.error} onRetry={list.reload} />
        : seqs.length === 0 ? <p className="small muted">No sequences yet. A sequence is one edit of this project's clips.</p>
        : (
          <ul className="seq-items">
            {seqs.map((s) => (
              <li key={s.id}>
                <button type="button" className="seq-item" aria-pressed={s.id === selectedId} onClick={() => onSelect(s.id)}>
                  <Film size={14} /> <span className="seq-name" title={s.name}>{s.name}</span>
                </button>
                {s.id === selectedId && (
                  <span className="seq-actions">
                    <Button variant="ghost" size="sm" icon aria-label={`Rename ${s.name}`} title="Rename"
                      onClick={() => { setName(s.name); setRenaming(s) }}><Pencil size={13} /></Button>
                    <Button variant="ghost" size="sm" icon aria-label={`Duplicate ${s.name}`} title="Duplicate"
                      onClick={async () => { const d = await api.duplicateSequence(s.id); list.reload(); onSelect(d.sequence.id) }}>
                      <Copy size={13} />
                    </Button>
                    <Button variant="ghost" size="sm" icon aria-label={`Delete ${s.name}`} title="Delete"
                      onClick={() => setDeleting(s)}><Trash2 size={13} /></Button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}

      {creating && (
        <FormDialog title="New sequence" submitLabel="Create" canSubmit={name.trim().length > 0}
          onClose={() => setCreating(false)}
          onSubmit={async () => {
            const f = FORMATS.find((x) => x.id === format)!
            const d = await api.createSequence(projectId, name.trim(), f.settings)
            list.reload()
            onSelect(d.sequence.id)
          }}>
          <div className="field">
            <label htmlFor="seq-name">Name</label>
            <input id="seq-name" className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="seq-format">Format</label>
            <select id="seq-format" className="select" value={format} onChange={(e) => setFormat(e.target.value)}>
              {FORMATS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
            </select>
          </div>
        </FormDialog>
      )}
      {renaming && (
        <FormDialog title="Rename sequence" submitLabel="Rename" canSubmit={name.trim().length > 0}
          onClose={() => setRenaming(null)}
          onSubmit={async () => { await api.renameSequence(renaming.id, name.trim()); list.reload() }}>
          <div className="field">
            <label htmlFor="seq-rename">Name</label>
            <input id="seq-rename" className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
          </div>
        </FormDialog>
      )}
      {deleting && (
        <ConfirmDialog title="Delete sequence?" confirmLabel="Delete" danger
          message={<>“{deleting.name}” will be removed from this project. Your media files are not affected.</>}
          onClose={() => setDeleting(null)}
          onConfirm={async () => {
            await api.deleteSequence(deleting.id)
            // M8 S6 (K10): drop it from the list first, or the open-the-first effect reopens the deleted sequence.
            const gone = deleting.id
            list.setData((d) => d && { ...d, sequences: d.sequences.filter((x) => x.id !== gone) })
            list.reload(); onSelect(null); onDeleted?.(deleting.name)
          }} />
      )}
    </div>
  )
}
