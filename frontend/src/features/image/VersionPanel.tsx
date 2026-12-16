import { Download, FileDown, Pencil, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { ConfirmDialog, FormDialog } from '../../components/Dialog'
import { Button } from '../../components/ui'
import { formatBytes, timeAgo } from '../../lib/format'
import { api } from '../../services/api'
import type { ExportMedia, ImageVersion, Job, Media, PlanStep } from '../../types/api'
import { ExportDialog } from './ExportDialog'

/** Actions for the image being viewed: rename / remove a version, export, past exports. */
export function VersionPanel({ viewing, version, versionNo, exports, opLabel, onChanged, onTrack, onRemoved }: {
  viewing: Media; version: ImageVersion | null; versionNo: number; exports: ExportMedia[]
  opLabel: (op: string) => string
  onChanged: () => void; onTrack: (j: Job) => void; onRemoved: () => void
}) {
  const [dialog, setDialog] = useState<'rename' | 'remove' | 'export' | null>(null)
  const [label, setLabel] = useState('')
  const name = version ? `Version ${versionNo}` : 'Original'
  const mine = exports.filter((e) => e.parent_media_id === viewing.id)

  return (
    <div className="version-panel">
      <div className="version-panel-head">
        <strong>{name}</strong>
        <span className="small muted">{version ? timeAgo(version.created_at) : 'never changed'}</span>
      </div>
      {version && (
        <>
          {version.label && <p className="small">{version.label}</p>}
          <ol className="applied-steps" aria-label="Edits in this version">
            {version.plan.steps.filter((s: PlanStep) => s.enabled).map((s, i) => <li key={i}>{opLabel(s.op)}</li>)}
          </ol>
        </>
      )}
      <div className="version-actions">
        <Button size="sm" onClick={() => setDialog('export')}><FileDown size={14} /> Export</Button>
        {version && <Button size="sm" onClick={() => { setLabel(version.label ?? ''); setDialog('rename') }}><Pencil size={14} /> Rename</Button>}
        {version && <Button size="sm" variant="ghost" onClick={() => setDialog('remove')}><Trash2 size={14} /> Remove</Button>}
      </div>
      {mine.length > 0 && (
        <div className="exports" aria-label="Exports">
          <span className="small muted">Exports</span>
          {mine.map((e) => (
            <a key={e.id} className="export-row" href={`${e.url}?download=1`}>
              <Download size={13} />
              <span>{(e.mime ?? '').replace('image/', '').toUpperCase()} · {e.width} × {e.height}</span>
              <span className="muted">{formatBytes(e.size_bytes)}</span>
            </a>
          ))}
        </div>
      )}

      {dialog === 'export' && (
        <ExportDialog media={viewing} name={name} onClose={() => setDialog(null)} onStarted={onTrack} />
      )}
      {dialog === 'rename' && version && (
        <FormDialog title={`Rename ${name}`} submitLabel="Save" canSubmit={label.trim().length > 0}
          onClose={() => setDialog(null)}
          onSubmit={async () => { await api.renameVersion(version.id, label.trim()); onChanged() }}>
          <div className="field">
            <label htmlFor="v-label">Name</label>
            <input id="v-label" className="input" maxLength={120} value={label} onChange={(e) => setLabel(e.target.value)} />
          </div>
        </FormDialog>
      )}
      {dialog === 'remove' && version && (
        <ConfirmDialog title={`Remove ${name}?`} confirmLabel="Remove" danger onClose={() => setDialog(null)}
          message={<>This version is removed from the project. Its file stays on disk, the original is not affected, and
            versions made from it are kept. You can restore it from “Removed versions”.</>}
          onConfirm={async () => { await api.deleteVersion(version.id); onRemoved(); onChanged() }} />
      )}
    </div>
  )
}
