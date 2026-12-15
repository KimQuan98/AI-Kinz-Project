import { ChevronDown, ChevronRight, RotateCcw, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useAsync } from '../hooks/useAsync'
import { formatBytes, timeAgo } from '../lib/format'
import { api } from '../services/api'
import type { Media, MediaUsage, Project, RemovedMedia } from '../types/api'
import { ConfirmDialog, DialogFrame } from './Dialog'
import { Button } from './ui'

function errText(e: unknown) { return e instanceof Error ? e.message : String(e) }

function pendingNote(n: number) {
  return n > 0 ? ` ${n} file${n === 1 ? ' is' : 's are'} in use right now and will be deleted the next time the server starts.` : ''
}

/**
 * "Delete…" for one media item: either remove it from the project (the file
 * is kept and can be restored) or delete it permanently with its versions.
 * Permanent delete is disabled, with the reason, while something uses it.
 */
export function DeleteMediaDialog({ media, removed = false, onRemoved, onPurged, onClose }: {
  media: Media
  /** Already removed from the project: only permanent delete is offered. */
  removed?: boolean
  onRemoved: () => void
  onPurged: (note: string) => void
  onClose: () => void
}) {
  const [usage, setUsage] = useState<MediaUsage | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [confirmPurge, setConfirmPurge] = useState(false)
  const [busy, setBusy] = useState<'remove' | 'purge' | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    api.mediaUsage(media.id).then((u) => { if (live) setUsage(u) }).catch((e) => { if (live) setLoadError(errText(e)) })
    return () => { live = false }
  }, [media.id])

  const blocked = usage && (usage.sequences.length > 0
    ? `Used in ${usage.sequences.map((s) => `“${s.name}”`).join(', ')}. Take it out of the sequence first.`
    : usage.active_jobs > 0 ? 'A job is processing this file. Cancel it or wait for it to finish first.' : null)

  async function run(kind: 'remove' | 'purge') {
    setBusy(kind); setError(null)
    try {
      if (kind === 'remove') {
        await api.removeMedia(media.id)
        onRemoved()
      } else {
        const r = await api.purgeMedia(media.id)
        onPurged(`Deleted “${media.filename}”${r.deleted > 1 ? ` and ${r.deleted - 1} version${r.deleted > 2 ? 's' : ''}` : ''}`
          + ` · ${formatBytes(r.freed_bytes)} freed.${pendingNote(r.pending_files)}`)
      }
      onClose()
    } catch (e) { setError(errText(e)) } finally { setBusy(null) }
  }

  return (
    <DialogFrame title={`Delete “${media.filename ?? 'file'}”?`} onClose={onClose}>
      <div className="delete-choices">
        {!removed && <div className="delete-choice">
          <strong>Remove from project</strong>
          <span className="small muted">Hidden from this project. The file stays on this computer and you can restore it
            from “Removed files”.</span>
          {usage && usage.sequences.length > 0 && (
            <span className="small delete-blocked" role="note">
              Used in {usage.sequences.length} sequence{usage.sequences.length > 1 ? 's' : ''}
              {' '}({usage.sequences.slice(0, 3).map((s) => `“${s.name}”`).join(', ')}{usage.sequences.length > 3 ? ', …' : ''}).
              {' '}{usage.sequences.length > 1 ? 'They keep' : 'It keeps'} the clip, shown as missing until you restore the file.
            </span>
          )}
          <Button onClick={() => run('remove')} disabled={!!busy}>{busy === 'remove' ? 'Removing…' : 'Remove'}</Button>
        </div>}
        <div className="delete-choice danger">
          <strong>Delete permanently</strong>
          <span className="small muted">
            {usage
              ? <>Deletes the file{usage.versions > 0 && <> and its {usage.versions} edited version{usage.versions > 1 ? 's' : ''}</>} from
                this computer and frees <strong>{formatBytes(usage.size_bytes)}</strong>. This cannot be undone.</>
              : loadError ?? 'Checking what uses this file…'}
          </span>
          {blocked && <span className="small delete-blocked" role="status">{blocked}</span>}
          {confirmPurge ? (
            <div className="delete-confirm">
              <span className="small">Delete it for good?</span>
              <Button size="sm" onClick={() => setConfirmPurge(false)} disabled={!!busy}>No</Button>
              <Button size="sm" variant="danger" onClick={() => run('purge')} disabled={!!busy}>
                {busy === 'purge' ? 'Deleting…' : 'Yes, delete'}
              </Button>
            </div>
          ) : (
            <Button variant="danger" onClick={() => setConfirmPurge(true)} disabled={!usage || !!blocked || !!busy}>
              <Trash2 size={14} /> Delete permanently
            </Button>
          )}
        </div>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="dialog-actions">
        <Button onClick={onClose} disabled={!!busy}>Cancel</Button>
      </div>
    </DialogFrame>
  )
}

/** Delete a project: hide it (files kept) or delete it and all its files. */
export function DeleteProjectDialog({ project, onDeleted, onClose }: {
  project: Project
  onDeleted: (note: string) => void
  onClose: () => void
}) {
  const [permanent, setPermanent] = useState(false)
  return (
    <ConfirmDialog title={`Delete “${project.name}”?`} danger
      confirmLabel={permanent ? 'Delete project and files' : 'Delete project'}
      message={
        <div style={{ display: 'grid', gap: 10 }}>
          <span>The project leaves your project list.</span>
          <label className="check-row">
            <input type="radio" name="del-mode" checked={!permanent} onChange={() => setPermanent(false)} />
            <span>Keep its files on this computer</span>
          </label>
          <label className="check-row">
            <input type="radio" name="del-mode" checked={permanent} onChange={() => setPermanent(true)} />
            <span>Also delete all its files permanently{project.media_count != null && ` (${project.media_count} item${project.media_count === 1 ? '' : 's'})`}. This cannot be undone.</span>
          </label>
        </div>
      }
      onClose={onClose}
      onConfirm={async () => {
        if (permanent) {
          const r = await api.purgeProject(project.id)
          onDeleted(`Deleted “${project.name}” · ${formatBytes(r.freed_bytes)} freed.${pendingNote(r.pending_files)}`)
        } else {
          await api.deleteProject(project.id)
          onDeleted(`Deleted “${project.name}”. Its files are still on this computer.`)
        }
      }} />
  )
}

/** Items removed from the project whose files are still kept: restore or delete. */
export function RemovedFiles({ projectId, refreshKey, onRestored, onNote }: {
  projectId: string
  refreshKey: number
  onRestored: (m: Media) => void
  onNote: (note: string) => void
}) {
  const list = useAsync(() => api.removedMedia(projectId), [projectId, refreshKey])
  const [open, setOpen] = useState(false)
  const [purging, setPurging] = useState<RemovedMedia | null>(null)
  const [error, setError] = useState<string | null>(null)
  const items = list.data?.media ?? []
  if (items.length === 0) return null
  const total = items.reduce((a, m) => a + m.size_bytes, 0)

  return (
    <div className="removed-files">
      <button type="button" className="removed-toggle small" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        Removed files ({items.length} · {formatBytes(total)})
      </button>
      {open && (
        <ul className="removed-list">
          {items.map((m) => (
            <li key={m.id}>
              <span className="removed-name" title={m.filename ?? ''}>{m.filename}</span>
              <span className="small muted">{formatBytes(m.size_bytes)} · removed {timeAgo(m.removed_at)}</span>
              <span className="removed-actions">
                <Button size="sm" variant="ghost" onClick={async () => {
                  setError(null)
                  try {
                    const r = await api.restoreMedia(m.id)
                    list.setData((d) => d && { media: d.media.filter((x) => x.id !== m.id) })
                    onRestored(r.media)
                  } catch (e) { setError(errText(e)) }
                }}><RotateCcw size={13} /> Restore</Button>
                <Button size="sm" variant="ghost" aria-label={`Delete ${m.filename} permanently`}
                  onClick={() => setPurging(m)}><Trash2 size={13} /> Delete</Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="form-error" role="alert">{error}</p>}
      {purging && (
        <DeleteMediaDialog media={purging} removed onClose={() => setPurging(null)} onRemoved={() => {}}
          onPurged={(note) => { list.setData((d) => d && { media: d.media.filter((x) => x.id !== purging.id) }); onNote(note) }} />
      )}
    </div>
  )
}
