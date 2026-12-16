import { ChevronDown, ChevronRight, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { Button } from '../../components/ui'
import { timeAgo } from '../../lib/format'
import { api } from '../../services/api'
import type { ImageVersion, RemovedVersion } from '../../types/api'

/** The number a version has among every version of the image that is not deleted for good (by creation). */
function numbering(versions: ImageVersion[], removed: RemovedVersion[]): Map<string, number> {
  const all = [...versions, ...removed].sort((a, b) => a.created_at.localeCompare(b.created_at))
  return new Map(all.map((v, i) => [v.id, i + 1]))
}

/**
 * M8 S7-F3: versions removed from the project whose files are still kept, each with Restore.
 * Built the same way as "Removed files" (a disclosure button with aria-expanded, a plain list, an alert on error).
 */
export function RemovedVersions({ versions, removed, onRestored, onFailed }: {
  versions: ImageVersion[]
  removed: RemovedVersion[]
  onRestored: (v: ImageVersion) => void
  onFailed: () => void               // reload: the list may have changed (e.g. 410, the file is gone)
}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  if (removed.length === 0) return null
  const no = numbering(versions, removed)
  const name = (v: RemovedVersion) => `V${no.get(v.id)}${v.label ? ` · ${v.label}` : ''}`

  return (
    <div className="removed-files removed-versions">
      <button type="button" className="removed-toggle small" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        Removed versions ({removed.length})
      </button>
      {open && (
        <ul className="removed-list">
          {removed.map((v) => (
            <li key={v.id}>
              <span className="removed-name" title={name(v)}>{name(v)}</span>
              <span className="small muted">removed {timeAgo(v.removed_at)}</span>
              <span className="removed-actions">
                <Button size="sm" variant="ghost" aria-label={`Restore V${no.get(v.id)}`} disabled={busy !== null}
                  onClick={async () => {
                    setError(null); setBusy(v.id)
                    try {
                      const r = await api.restoreVersion(v.id)
                      onRestored(r.version)
                    } catch (e) {
                      setError(e instanceof Error ? e.message : String(e)); onFailed()
                    } finally { setBusy(null) }
                  }}><RotateCcw size={13} /> Restore</Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="form-error" role="alert">{error}</p>}
    </div>
  )
}
