import { Loader2 } from 'lucide-react'
import { timeAgo } from '../../lib/format'
import type { ImageVersion, Job, Media } from '../../types/api'

const ACTIVE = new Set(['queued', 'validating', 'scheduled', 'processing'])

/** Original + every saved version (+ edits still running). Click to view. */
export function VersionStrip({ original, versions, numbers, jobs, viewId, onView }: {
  original: Media; versions: ImageVersion[]; jobs: Job[]; viewId: string
  numbers: Map<string, number>        // the page's one numbering (versionNumbers): removed versions keep theirs
  onView: (mediaId: string) => void
}) {
  const running = jobs.filter((j) => j.type === 'image.edit' && ACTIVE.has(j.status))
  return (
    <div className="versions" role="listbox" aria-label="Versions">
      <button type="button" role="option" aria-selected={viewId === original.id}
        className="version-chip vbtn" onClick={() => onView(original.id)}>
        <div className="vthumb"><img src={original.url} alt="" /></div>
        <span>Original</span>
      </button>
      {versions.map((v) => (
        <button key={v.id} type="button" role="option" aria-selected={viewId === v.media.id}
          className="version-chip vbtn" onClick={() => onView(v.media.id)}
          title={`${v.label || 'Edit'} · ${timeAgo(v.created_at)}`}>
          <div className="vthumb"><img src={v.media.url} alt="" loading="lazy" /></div>
          <span>V{numbers.get(v.id) ?? '?'}{v.parent_version_id ? ' ↳' : ''}</span>
        </button>
      ))}
      {running.map((j) => (
        <div key={j.id} className="version-chip" title={j.current_step ?? 'Waiting'}>
          <div className="vthumb running"><Loader2 size={16} className="spin" /><span>{Math.round(j.progress)}%</span></div>
          <span>Saving…</span>
        </div>
      ))}
    </div>
  )
}
